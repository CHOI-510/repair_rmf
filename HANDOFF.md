# L2 양방향 협상 재현

저장소 루트, 기존 `repair-rmf:jazzy` 이미지, 협동3 Fake와 `repair_interfaces`가 설치된 ROS Jazzy overlay를 사용한다. 아래 경로는 검증 PC 기준이다. Overlay가 다른 위치에 있으면 설치 경로에 맞게 읽기 전용 마운트와 `source` 경로를 바꾼다.

```bash
out=$(mktemp -d /tmp/l2-bidir-product.XXXXXX)
coop=/home/eunjeong/3rd_project_ws
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD:/rmf:ro" -v "$coop:$coop:ro" -e COOP="$coop" \
  -v "$out:/out" -w /rmf --entrypoint bash repair-rmf:jazzy -c '
    set -eo pipefail
    source /opt/ros/jazzy/setup.bash
    source "$COOP/install/local_setup.bash"
    source scripts/env_poc.sh
    export ROS_DOMAIN_ID=152 PYTHONPATH="/rmf:${PYTHONPATH:-}" PYTHONDONTWRITEBYTECODE=1
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    for trial in 1 2 3; do
      python3 tools/l2/verify.py --scenario bidirectional --timed --evidence "/out/trial-$trial"
    done
  '
printf '%s\n' "$out"
```

`observations.json`에는 RMF Schedule/협상 메시지와 시각이 있는 Fake pose가 남는다. 양방향 `result.json`은 전체 판정을 통과한 실행에서만 생성하며 MoveTo별 참가자 계획 revision, UUID, Action terminal과 완료 pose를 기록한다. 검증기는 성공·실패 시 자신의 launch 그룹을 종료한다. 로그는 실행 디렉터리에서 확인한다.

검증된 실행별 요약은 [`tools/l2/evidence/bidirectional/`](tools/l2/evidence/bidirectional/)에 있다. 원본 관측은 `/tmp/l2-product-verified.Gm7eLT`에 남겼다. 독립 증명 재실행 자료는 `/tmp/l2-product-proof.ZtLRBb/evidence`에 있다.

같은 컨테이너의 기존 회귀에서는 `unset FASTRTPS_DEFAULT_PROFILES_FILE`을 생략한다. `verify.py --scenario`에 `lane-closed`, `lane-reopen`, `cancel`, `offline`을 각각 전달한다. `plan-replaced` 또는 `negotiation-active`에는 `--timed`를 추가하고 각 실행에 고유한 `--evidence` 경로를 사용한다. 단위 검증은 `PYTHONPATH=tools/l2 python3 -B -m unittest discover -s tools/l2/tests`로 실행한다.

현장 적용 전에 실제 그래프와 이동 백엔드가 허가된 구간을 실행하고 장애 시 구간 권한을 보존하는지 검증해야 한다. 합성 clearance 수치를 현장 주행 근거로 사용하지 않는다.
