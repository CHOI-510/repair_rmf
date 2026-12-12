#!/usr/bin/env bash
# CPU/Fake regression only. Use a local Jazzy image with the RMF packages.
set -euo pipefail
if (( $# < 1 || $# > 2 )); then
  echo "Usage: $0 <coop-git-checkout> [local-image]" >&2
  exit 2
fi
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
coop=$(realpath "$1")
image=$(docker image inspect --format '{{.Id}}' "${2:-repair-rmf:jazzy}")
coop_sha=5a536899443a129df97344d06e6197abee050447
out=$(mktemp -d /tmp/l1-observer-preflight.XXXXXXXX)
printf 'Evidence: %s\n' "$out"
mkdir "$out/coop" "$out/evidence"
git -C "$coop" archive "$coop_sha" | tar -x -C "$out/coop"
printf 'head=%s\ncoop=%s\nimage=%s\n' "$(git -C "$repo" rev-parse HEAD)" "$coop_sha" "$image" \
  > "$out/evidence/manifest.txt"
git -C "$repo" status --short >> "$out/evidence/manifest.txt"

docker run -i --rm --pull never --network none --cidfile "$out/container.id" \
  --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$repo:/rmf:ro" -v "$out/coop:/coop:ro" -v "$out/evidence:/out" \
  --entrypoint bash "$image" -s <<'CONTAINER' 2>&1 | tee "$out/evidence/console.log"
set -eo pipefail
source /opt/ros/jazzy/setup.bash
export L1_JAZZY_PYTHONPATH=$PYTHONPATH
source /rmf/scripts/env_poc.sh
export ROS_LOG_DIR=/out/ros
colcon --log-base /out/colcon build --base-paths /coop /rmf \
  --build-base /tmp/build --install-base /tmp/install > /out/build.log 2>&1 || {
    tail -n 40 /out/build.log
    exit 1
  }
source /tmp/install/setup.bash
failed=0
check() {
  local name=$1 code=0
  shift
  "$@" > "/out/$name.log" 2>&1 || code=$?
  printf '%s\t%s\n' "$name" "$code" | tee -a /out/results.tsv
  if (( code != 0 )); then
    failed=1
    tail -n 40 "/out/$name.log"
  fi
}
check installed-cli timeout --kill-after=20 450 ros2 run repair_rmf l1_observer --help

shop_blocked() {
  local code=0
  # No independently measured charge_B evidence or approved graph exists yet.
  timeout 20 /tmp/install/repair_rmf/lib/repair_rmf/l1_observer preflight --seconds 1 \
    --map /coop/repair_navigation/maps/shop.yaml > /out/shop-preflight.jsonl || code=$?
  test "$code" = 1 || return 1
  python3 - <<'PYTHON'
import json
from pathlib import Path

result = json.loads(Path('/out/shop-preflight.jsonl').read_text().splitlines()[-1])
assert result['verdict'] == 'BLOCKED', result
assert 'charge_B_measurement_missing' in result['blockers'], result
assert not any(reason.startswith('shop_map_invalid') for reason in result['blockers']), result
print('PASS: existing shop raster is readable and unmeasured charge_B blocks preflight')
PYTHON
}
check shop-blocked shop_blocked
check unit timeout --kill-after=20 450 python3 -m pytest -q -p no:cacheprovider /rmf/tests
check observer-fixture timeout --kill-after=20 450 env L1_POC3_FAKE=1 python3 -m pytest -q -p no:cacheprovider \
  --basetemp=/out/observer-fixture /rmf/tests/l1_observer_e2e.py
check coop-contract timeout --kill-after=20 450 python3 -m pytest -q -p no:cacheprovider \
  /coop/repair_control/test/test_move_backend.py /coop/repair_control/test/test_rmf_backend.py \
  /coop/repair_control/test/test_tf_pose.py /coop/repair_control/test/test_isaac_links.py
check poc1-fake timeout --kill-after=20 450 bash /rmf/scripts/verify_poc1.sh --case all --evidence /out/poc1
for backend in fsm rmf; do
  check "$backend-fake" timeout --kill-after=20 450 python3 -u /rmf/tests/control_backend_e2e.py "$backend" "/out/$backend"
done
check sim-tf-fake timeout --kill-after=20 450 python3 -u /rmf/tests/sim_tf_e2e.py /out/sim-tf
exit "$failed"
CONTAINER
