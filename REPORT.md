# A02 · Open-RMF L2 Traffic Integration

## 완료 작업

- `repair_rmf` 기준 SHA `564c44079486e7fce3ea0822ba70bdafc59d9628`에서 로컬 브랜치 `local/rmf-l2-20261213`의 통합 커밋 `5edef3133d2ae44cccf66f3f4d34a086f0166d1f`을 만들었다.
- 본체 Adapter가 두 로봇의 Schedule participant를 등록한다. `strict_traffic`이 켜지면 최신 Notice, resolved Conclusion, 두 participant의 updating Ack와 일치하는 ItinerarySet revision을 확인한다. 승인한 itinerary의 출발 시각까지 대기하고 같은 계획을 실행 백엔드에 전달한다.
- 이동 중 계획을 교체할 때 이전 MoveTo를 취소하고 Action 종결 상태를 확인한다. 그 이후 수신한 신선한 pose가 200 ms 이상 위치와 yaw 허용 오차 내에 머무르면 대체 계획의 출발을 허용한다. 미확인 종결 응답은 Action 소유권을 유지한다.
- `zone_lanes_file`을 지정하면 구역 잠금 스냅샷으로 lane을 닫고 마지막 구역 잠금이 해제되면 연다. `lane_ack`는 Adapter의 스냅샷 처리 확인이다. 장비 실행 권한은 협동3의 기존 인터락이 관리한다.

## 변경 파일과 재사용 근거

| 변경 파일 | 재사용 |
|---|---|
| `repair_rmf/adapter.py`, `traffic.py`, `schedule_gate.py`, `zone_lanes.py`, `package.xml` | 본체 다중 로봇 `be87fba`, 구역 Lane Closure `28753cf`, strict revision 승인 `215ae5c`, 이동 중 재협상 `98a6462` |
| `tests/test_traffic.py`, `tests/test_pose_status.py`, `tests/test_zone_lanes.py` | 정지·오래된 callback·TF stale·복수 잠금 회귀 |
| `tools/l2/fixture.py`, `verify.py`, `conflict_fixture.py`, `timed_fake.py`, `negotiation_trace.py`, `schedule_gate.py`, `config/*.yaml`, `tests/*.py` | `1093abd → 215ae5c → 98a6462`의 Fake 검증기를 본체 Adapter에 연결 |

로컬 및 origin 추적 브랜치를 대조했다. 독립 증명 `15ea5b0`과 최소 재현 `7a7fe74`는 비교 기준으로 사용했다. L1·C3 회귀 기준은 `aa9d042`, `31374dc`, `aa70d0f`, `fee85bc`에서 확인했다. L23·복구 브랜치 `f04d7ec`, `651d90f`는 인터락 및 원장 경계를 확인하는 데 사용했다.

## 검증 결과

기존 `repair-rmf:jazzy` 이미지에서 네트워크 격리, ROS domain 141, LOCALHOST, 컨테이너별 ROS_HOME으로 실행했다. 단위 테스트는 본체 23개와 L2 8개 PASS. 패키지 빌드와 기존 PoC 1 CPU/Fake E2E 5개(정상·취소·실패·타임아웃·stale) PASS.

| 실제 Jazzy Schedule + 본체 Adapter + TimedFake | 결과 |
|---|---|
| 양방향 병목 | 최초 itinerary 최소 간격 ≈0 m. Schedule Notice, 양방향 proposal, resolved Conclusion과 양쪽 Ack 및 MoveTo revision 일치. robot2가 시작점에서 1.20초 대기(정지 pose 12개) 후 siding 경로로 재개. 관측 최소 간격 2.278 m. 두 Action 경로·최종 pose·RMF 작업 완료 및 네 프로세스 정상 종료 |
| 이동 중 재협상 | 두 로봇이 움직이는 동안 실제 Schedule에 충돌 itinerary 제출. 두 Action 취소 종결 및 정지 pose 확인 후 승인된 새 plan으로 재개. 최소 2.259 m, 두 작업 완료 |
| Ack 지연 / Action 종결 지연 | 약 2.48초 peer Ack 지연과 약 2.5초 Action 종결 지연 동안 대체 MoveTo 보류. 이후 각각 두 작업 완료. 최소 2.279 m / 2.581 m |
| 이동 중 Lane Closure | 중앙 lane 4–7 폐쇄 뒤 두 대가 siding으로 재계획 및 이동 완료. 최소 3.064 m. 공유 잠금 해제 및 lane reopen은 단위 테스트 |
| 미해결 협상 / 취소 / 오프라인 | 미해결 Conclusion과 양쪽 이전 Action 취소를 확인했고 대체 MoveTo는 0건. 취소·오프라인 주입 중 해당 로봇의 재출발 억제 확인. 결함 케이스는 정상 완료에 합산하지 않았다 |

양방향 성공 기준은 1.34 m, 이동 중 재협상 성공 기준은 1.54 m였다. 첫 실행에서는 RMF가 itinerary 등록 전에 우회하도록 계획해 Notice가 발생하지 않아 실패로 기록했다. 현재 검증기는 이 경우에만 기존 정면 충돌 itinerary를 Schedule에 제출한다. 최종 양방향 PASS에서는 초기 주입 없이 실제 충돌이 발생했다.

로컬 원본은 `/tmp/a02-final.mg5O5o`(시나리오별 `observations.json`, `result.json`, 프로세스 로그), 초기 실패는 `/tmp/a02-first.FoHUq8` 및 `/tmp/a02-suite.ClcTfX`, 최종 단위 결과는 `/tmp/a02-unit-final.5AH0S5`에 있다.

## 통합 의존성 및 남은 BLOCKER

- `strict_traffic:=true`, `allow_concurrent_motion:=true`, `robots:=robot1,robot2`는 동일 fleet/graph에 등록된 두 AMCL Fake와 승인 itinerary를 소비하는 MoveTo 서버를 요구한다. `/<robot>/l2_itinerary`를 구독하는 TimedFake를 사용했다. 구독자가 없는 일반 MoveTo는 strict 등록을 차단한다. Strict 모드는 최신 쌍의 협상 승인에 의존하므로 사전 우회만 있는 요청에서는 출발 보류가 재현된다.
- 기본 Adapter는 robot1 단일 구동이다. 협동3 기본 이동 경로는 FSM이며 기존 동시 transit 제한과 장비 인터락을 계속 적용한다. 협동3 저장소와 `repair_interfaces`는 변경 범위 밖이다.
- 통합 담당자가 협동3 관제의 동시 transit·목적지 예약·구역 잠금·D7 복구 경계와 Adapter를 격리 환경에서 함께 검증해야 한다. 실측 graph와 timed itinerary를 지키는 이동 백엔드가 배포 선행 조건이다. Isaac/GPU/실장비, 관제 포함 병목, RMF 재시작 후 권한 복원은 미검증이다.

## 재현

저장소 루트에서 기존 CPU 이미지와 읽기 전용 협동3 overlay를 사용한다. Docker 소켓에 대한 그룹 권한이 세션에 있어야 한다.

```bash
out=$(mktemp -d /tmp/a02-l2.XXXXXX)
coop=/home/eunjeong/3rd_project_ws
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e ROS_HOME=/tmp/ros-a02 -e COOP="$coop" \
  -v "$PWD:/rmf:ro" -v "$coop:$coop:ro" -v "$out:/out" \
  -w /rmf --entrypoint bash repair-rmf:jazzy -c '
    set -eo pipefail
    source /opt/ros/jazzy/setup.bash
    source "$COOP/install/local_setup.bash"
    source scripts/env_poc.sh
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    export PYTHONPATH=/rmf:/rmf/tools/l2:$PYTHONPATH PYTHONDONTWRITEBYTECODE=1
    python3 -m pytest -q -p no:cacheprovider tests
    python3 -m unittest discover -s tools/l2/tests
    for scenario in bidirectional moving-replan moving-ack-delay moving-terminal-hold \
        moving-lane-close moving-reject moving-cancel moving-offline; do
      python3 -u tools/l2/verify.py --scenario "$scenario" --evidence "/out/$scenario"
    done
  '
printf '%s\n' "$out"
```
