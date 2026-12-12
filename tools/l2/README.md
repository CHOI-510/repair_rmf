# Level 2 CPU/Fake PoC

기존 Jazzy + Open-RMF 컨테이너를 `--network none`으로 실행한다. 공유 ROS 환경에 연결하지 않는다. 기존 `docker/Dockerfile`과 `docs/LEVEL1_HANDOFF.md`의 협동3 Fake 및 repair_rmf 빌드 절차를 사용한다. 컨테이너에서 Jazzy와 두 overlay를 source한 뒤 저장소 루트에서 실행한다.

```bash
source scripts/env_poc.sh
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
