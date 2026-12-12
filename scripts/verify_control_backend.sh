#!/usr/bin/env bash
# 협동3 feature 체크아웃 + repair_rmf 를 네트워크 격리 컨테이너에서 빌드하고 fsm · rmf 를 Fake 로 검증.
# 사용: verify_control_backend.sh <협동3 checkout> <결과 디렉터리> [이미지]
set -euo pipefail
coop=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2"); image=${3:-repair-rmf:jazzy}
rmf=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
docker image inspect "$image" >/dev/null 2>&1 || docker build -t "$image" "$rmf/docker"
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$coop:/coop:ro" -v "$rmf:/rmf:ro" -v "$out:/out" --entrypoint bash "$image" -c '
set -eo pipefail
source /opt/ros/jazzy/setup.bash
colcon --log-base /tmp/log build --base-paths /coop /rmf --build-base /tmp/build --install-base /tmp/install >/out/build.log 2>&1
source /tmp/install/setup.bash
source /rmf/scripts/env_poc.sh
for backend in fsm rmf; do python3 -u /rmf/tests/control_backend_e2e.py $backend /out/$backend; done
if [ -f /coop/repair_database/repair_database/request_ledger.py ]; then
  python3 -u /rmf/tests/control_restart_e2e.py /out/restart
  python3 -u /rmf/tests/multi_robot_e2e.py /out/multi
fi
' 2>&1 | tee "$out/console.log"
