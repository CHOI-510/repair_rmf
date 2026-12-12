#!/usr/bin/env bash
# CPU/Fake only. Run from the desktop QA checkout.
set -euo pipefail
if (( $# < 1 || $# > 2 )); then
  echo "Usage: $0 <coop-git-checkout> [local-image]" >&2
  exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
coop=$(realpath "$1")
image=$(docker image inspect --format '{{.Id}}' "${2:-repair-rmf:jazzy}")
integration=aa9d042e57eb4dbd11ce41a422f6a2f7c737f856
validation=9298b748eecc6435f49606d7399d60d7b459bf86
coop_sha=5a536899443a129df97344d06e6197abee050447
run=$(mktemp -d /tmp/desktop-l1-cpu-qa.XXXXXXXX)
printf 'Evidence: %s\n' "$run"
mkdir -p "$run"/{integration,validation,coop,evidence}
printf 'integration=%s\nvalidation=%s\ncoop=%s\nimage=%s\n' \
  "$integration" "$validation" "$coop_sha" "$image" > "$run/evidence/manifest.txt"
git -C "$repo" archive "$integration" | tar -x -C "$run/integration"
git -C "$repo" archive "$validation" | tar -x -C "$run/validation"
git -C "$coop" archive "$coop_sha" | tar -x -C "$run/coop"

docker run -i --rm --pull never --network none --cidfile "$run/container.id" --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$run/integration:/rmf:ro" -v "$run/validation:/validation:ro" \
  -v "$run/coop:/coop:ro" -v "$run/evidence:/out" \
  --entrypoint bash "$image" -s <<'CONTAINER' 2>&1 | tee "$run/evidence/console.log"
set -eo pipefail
source /opt/ros/jazzy/setup.bash
source /rmf/scripts/env_poc.sh
export ROS_LOG_DIR=/out/ros
dpkg-query -W 'ros-jazzy-rmf*' > /out/rmf-packages.txt

failed=0
check() {
  local name=$1 code=0
  shift
  timeout --kill-after=20 450 "$@" > "/out/$name.log" 2>&1 || code=$?
  printf '%s\t%s\n' "$name" "$code" | tee -a /out/results.tsv
  if (( code != 0 )); then
    failed=1
    tail -n 30 "/out/$name.log"
  fi
}

# Prevent the two repair_rmf packages from being discovered in the same build.
if ! colcon --log-base /out/colcon build --base-paths /coop /rmf \
  --build-base /tmp/build --install-base /tmp/install > /out/build.log 2>&1; then
  tail -n 40 /out/build.log
  exit 1
fi
source /tmp/install/setup.bash
python3 - <<'PYTHON'
import json
from pathlib import Path
import yaml

locations = yaml.safe_load(Path('/coop/repair_common/config/locations.yaml').read_text())
point = locations['locations']['charge_A']
Path('/out/charge-A-only.json').write_text(json.dumps({'charge_A': [point['x'], point['y']]}))
PYTHON
check charge-a-map python3 /validation/tools/l1_validation/prepare_graph.py \
  --map /coop/repair_navigation/maps/shop.yaml --measured /out/charge-A-only.json --inspect
check integration-unit env PYTHONPATH="/rmf:${PYTHONPATH:-}" python3 -m pytest -q -p no:cacheprovider /rmf/tests
check validation-unit bash /validation/tools/l1_validation/verify_l1.sh unit
check validation-cpu bash /validation/tools/l1_validation/verify_l1.sh cpu
check validation-ros-tf bash /validation/tools/l1_validation/verify_l1.sh ros-tf

check coop-contract python3 -m pytest -q -p no:cacheprovider \
  /coop/repair_control/test/test_move_backend.py /coop/repair_control/test/test_rmf_backend.py \
  /coop/repair_control/test/test_tf_pose.py /coop/repair_control/test/test_isaac_links.py
# Diagnostic: validation preflight imports constants supplied by integration.
check validation-native-observe env PYTHONPATH="/validation:${PYTHONPATH:-}" L1_POC3_FAKE=1 L1_HEALTHY_PREFLIGHT=1 \
  python3 -m pytest -q -p no:cacheprovider --basetemp=/out/observer-fixture \
  /validation/tools/l1_validation/tests/test_poc3_observe.py
check integration-fake-observe env PYTHONPATH="/rmf:${PYTHONPATH:-}" L1_POC3_FAKE=1 L1_HEALTHY_PREFLIGHT=1 \
  python3 -m pytest -q -p no:cacheprovider --basetemp=/out/integration-observer-fixture \
  /validation/tools/l1_validation/tests/test_poc3_observe.py
check poc1-fake bash /rmf/scripts/verify_poc1.sh --case all --evidence /out/poc1
for backend in fsm rmf; do
  check "$backend-fake" python3 -u /rmf/tests/control_backend_e2e.py "$backend" "/out/$backend"
done
check sim-tf-fake python3 -u /rmf/tests/sim_tf_e2e.py /out/sim-tf
exit "$failed"
CONTAINER
