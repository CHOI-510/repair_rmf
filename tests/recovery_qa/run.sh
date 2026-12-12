#!/usr/bin/env bash
set -euo pipefail

coop=$(realpath "${1:?usage: bash tests/recovery_qa/run.sh COOP_CHECKOUT}")
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
out=$(mktemp -d /tmp/repair-rmf-d7-d11.XXXXXXXX)
mkdir "$out/evidence"
printf 'Output: %s\n' "$out"
git -C "$coop" rev-parse HEAD > "$out/coop-sha"

docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$coop,dst=/coop,readonly" \
  --mount "type=bind,src=$repo,dst=/repo,readonly" \
  --mount "type=bind,src=$out,dst=/out" \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo -e ROS_DOMAIN_ID=141 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  -e RECOVERY_QA_COOP=/coop -e RECOVERY_QA_EVIDENCE=/out/evidence \
  -w /out "${RECOVERY_QA_IMAGE:-repair-rmf:jazzy}" \
  python3 -m pytest -p no:cacheprovider --basetemp=/out/pytest -q /repo/tests/recovery_qa \
  | tee "$out/pytest.log"
