# Level 2 CPU/Fake PoC

기존 Jazzy + Open-RMF 컨테이너를 `--network none`으로 실행한다. 공유 ROS 환경에 연결하지 않는다. 기존 `docker/Dockerfile`과 `docs/LEVEL1_HANDOFF.md`의 협동3 Fake 및 repair_rmf 빌드 절차를 사용한다. 컨테이너에서 Jazzy와 두 overlay를 source한 뒤 저장소 루트에서 실행한다.

```bash
source scripts/env_poc.sh
export ROS_DOMAIN_ID=152
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
python3 tools/l2/verify.py --evidence "$(mktemp -d /tmp/l2.XXXXXX)"
```

정상 및 오류 시 검증기가 자식 launch를 종료한다. Ctrl+C로 중단할 수 있다. 작업 결과와 원본 로그는 지정한 임시 폴더에 남는다.

`disjoint_edges`는 각 로봇이 자신의 시작점에서 3 m 떨어진 대기점으로 이동하는 시나리오다. 기존 Fake는 직선 보간하므로 이 시나리오는 단일 직선 구간만 사용한다. 교차로, 양방향 병목, spur, 우회 구간은 후속 fixture이며 현장 동선이 아니다.

## 지도 정적 검사와 결과 형식

```bash
shop=~/3rd_project_ws/src/repair_project
python3 tools/l2/check_map.py "$shop/repair_navigation/maps/shop.yaml" "$shop/repair_common/config/locations.yaml"
```

지도 검사에는 Pillow와 PyYAML이 필요하다. `--lanes`로 이미 근거를 확보한 방향별 이름 쌍만 전달하면 정적 장애물, 장비 직사각형, 방향별 연결성을 검사한다. 미측정 구간은 자동으로 만들지 않는다.

Level 3 소비자는 `data_kind=actual` 레코드만 집계한다. `fixtures/disjoint.example.json`은 형식 예시다. 좌표와 변위는 미터, 요청 시각은 Unix 초다. 변위는 샘플을 따라 잰 주행 거리와 구분된다. Activity ID, 협상 근거, 최소 거리와 복구 수치는 현재 수집하지 않는다.

`--scenario`로 `disjoint`, `lane-closed`, `lane-reopen`, `crossing`, `cancel`, `offline`을 선택한다. 실행마다 새 evidence 폴더를 사용한다. crossing은 Action과 작업이 완료되어도 Fake footprint 간격 검사에 실패하면 종료 코드가 0이 아니다. 별도의 `observations.json`에 최소 표본 간격과 수신한 협상 메시지가 기록된다. 이 간격은 서로 다른 pose 메시지의 최근 표본을 비교한 값이다.

### 3차 교통 실험

`--network none`인 기존 이미지 안에서 `source scripts/env_poc.sh` 뒤 `export ROS_DOMAIN_ID=152`로 덮어쓴다. 외부로 내보낼 결과 경로는 별도 runtime 마운트로 지정한다.

```bash
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
python3 tools/l2/verify.py --scenario junction --timed --evidence "$(mktemp -d /tmp/l2-junction.XXXXXX)"
python3 tools/l2/verify.py --scenario crossing --timed --evidence "$(mktemp -d /tmp/l2-bottleneck.XXXXXX)"
```

`junction`은 출구를 분리한 교차로이고 `crossing`은 양쪽 목표가 상대 로봇의 중간 waypoint인 기존 병목이다. `--timed`는 RMF itinerary 구간의 출발 및 이동 시각을 사용하는 실험 Fake를 활성화한다. 관측 파일은 itinerary set/delay, 실제 pose stamp, RMF 협상 이벤트 및 native traffic 대기 구간을 기록한다. 최소 중심 거리 기준은 footprint 두 개의 합 1.34 m이며, pose 시각을 맞추기 위해 최대 0.2초 떨어진 양쪽 표본만 선형 보간한다.

최종 추가 시나리오도 같은 격리 컨테이너 환경에서 실행한다.

```bash
python3 tools/l2/verify.py --scenario negotiation --evidence "$(mktemp -d /tmp/l2-negotiate.XXXXXX)"
python3 tools/l2/verify.py --scenario guarded-bottleneck --timed --evidence "$(mktemp -d /tmp/l2-guard.XXXXXX)"
python3 tools/l2/verify.py --scenario plan-replaced --timed --evidence "$(mktemp -d /tmp/l2-replan.XXXXXX)"
```

`negotiation`은 Schedule만 조작하며 MoveTo를 보내지 않는다. `guarded-bottleneck`은 clearance 기반 대기와 제한 시간 이후 취소를 시험한다. `plan-replaced`는 활동 중인 한 로봇의 Schedule 계획을 교체한다. `initial_plan_min_separation_m`은 두 최초 L1 route를 비교하고 시작·종료점의 pose를 공통 관측 구간에서 유지한 진단값이다. 실제 pose 간격은 별도 필드로 남긴다.
