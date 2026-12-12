#!/usr/bin/env bash
# 협동3 체크아웃 + 이 저장소를 네트워크 격리 컨테이너에서 빌드하고 통합 스택을 Fake 로 1회 검증.
# 사용: verify_integrated.sh <협동3 checkout> <빈 결과 dir> [이미지]
set -euo pipefail
coop=$(realpath "$1"); mkdir -p "$2"; out=$(realpath "$2"); image=${3:-repair-rmf:jazzy}
rmf=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[ -z "$(ls -A "$out")" ] || { echo "결과 디렉터리가 비어 있지 않음: $out" >&2; exit 2; }
sha="$(git -C "$coop" rev-parse HEAD)+$(git -C "$rmf" rev-parse HEAD)"
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
  -e SOURCE_SHA="$sha" -v "$coop:/coop:ro" -v "$rmf:/rmf:ro" -v "$out:/out" --entrypoint bash "$image" -c '
set -eo pipefail
source /opt/ros/jazzy/setup.bash
colcon --log-base /tmp/log build --base-paths /coop /rmf --build-base /tmp/build --install-base /tmp/install >/out/build.log 2>&1
source /tmp/install/setup.bash
source /rmf/scripts/env_poc.sh
python3 -u /rmf/tests/integrated_live_e2e.py /out
' 2>&1 | tee "$out.console.log"
