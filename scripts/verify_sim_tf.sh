#!/usr/bin/env bash
# sim time + TF 위치 소스 Fake E2E (네트워크 격리 컨테이너). 사용: verify_sim_tf.sh <협동3 checkout> <결과 디렉터리> [이미지]
set -euo pipefail
coop=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2"); image=${3:-repair-rmf:jazzy}
rmf=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$coop:/coop:ro" -v "$rmf:/rmf:ro" -v "$out:/out" --entrypoint bash "$image" -c '
set -eo pipefail
source /opt/ros/jazzy/setup.bash
colcon --log-base /tmp/log build --base-paths /coop /rmf --packages-up-to repair_rmf repair_interfaces \
  --build-base /tmp/build --install-base /tmp/install >/out/build.log 2>&1
source /tmp/install/setup.bash
source /rmf/scripts/env_poc.sh
timeout 400 python3 -u /rmf/tests/sim_tf_e2e.py /out
' 2>&1 | tee "$out/console.log"
