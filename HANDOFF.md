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


## 동시 이동 중 재협상 QA

기준 브랜치 `agent/l2-bidir-product-integration`의 원격 SHA는 `215ae5cd6bfd3107e0c07ef10dafb76b091c944f`다. 후속 브랜치 `agent/l2-bidir-moving-replan-qa`의 전용 worktree에서 실행한다. 아래는 같은 CPU 이미지와 읽기 전용 overlay를 사용하되 격리 도메인 158을 지정한다.

```bash
out=$(mktemp -d /tmp/l2-moving-replan.XXXXXX)
coop=/home/eunjeong/3rd_project_ws
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD:/rmf:ro" -v "$coop:$coop:ro" -e COOP="$coop" \
  -v "$out:/out" -w /rmf --entrypoint bash repair-rmf:jazzy -c '
    set -eo pipefail
    source /opt/ros/jazzy/setup.bash
    source "$COOP/install/local_setup.bash"
    source scripts/env_poc.sh
    export ROS_DOMAIN_ID=158 PYTHONPATH="/rmf:${PYTHONPATH:-}" PYTHONDONTWRITEBYTECODE=1
    PYTHONPATH=/rmf/tools/l2:$PYTHONPATH python3 -B -m unittest discover -v -s tools/l2/tests
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    for i in 1 2 3; do
      python3 -u tools/l2/verify.py --scenario moving-replan --timed --evidence "/out/run-$i"
    done
    for i in 1 2 3; do
      python3 -u tools/l2/verify.py --scenario moving-reject --timed --evidence "/out/reject-$i"
    done
    for scenario in moving-ack-delay moving-terminal-hold moving-cancel moving-offline moving-lane-close; do
      python3 -u tools/l2/verify.py --scenario "$scenario" --timed --evidence "/out/$scenario"
    done
  '
printf '%s\n' "$out"
```

최초 태스크가 일정 단계에서 이미 충돌을 회피하면 동시 이동 fixture가 출발하지 않는다. 해당 실행을 실패로 기록하고 `observations.json`의 초기 itinerary와 Notice를 확인한다. 결함 시험의 취소·오프라인은 안전한 상태를 관측한 뒤 미완료 작업을 정리하므로 후속 terminal을 재협상 성공으로 집계하지 않는다.

기존 `bidirectional --timed`를 도메인 158에서 세 번 실행한다. `lane-closed`, `lane-reopen`, `cancel`, `offline`, `negotiation`, `plan-replaced --timed`, `negotiation-active --timed`는 `FASTRTPS_DEFAULT_PROFILES_FILE`을 유지한 각 고유 evidence 경로에서 실행한다.

후속 증거는 [실행별 JSON](tools/l2/evidence/moving-replan/)에 있다. 각 컨테이너가 생성한 launch 로그와 원본 pose·Schedule 메시지는 별도 `/tmp` 실행 경로에 보존한다.
