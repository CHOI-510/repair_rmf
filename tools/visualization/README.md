# 협동3 RMF 관측 대시보드

2026-12-18 시연용 읽기 전용 보조 화면. Python 3.10+와 PyYAML을 사용한다. Fixture와 Replay는 ROS, Docker, GPU 없이 실행한다.

## 실행

저장소 루트에서 실행하고 브라우저에서 <http://127.0.0.1:8155>를 연다. 종료는 서버 터미널에서 Ctrl+C. 동일 명령을 다시 시작하면 처음부터 재생한다. 재생 시간은 첫 상태 조회에서 시작되며 같은 서버를 보는 브라우저가 공유한다. 기본 포트가 사용 중이면 `--port 8156`처럼 다른 포트를 선택한다.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/serve.py
```

- Fixture는 약 15초 동안 작업 배정, 명시적 양보, lane 차단과 우회, 장비 구역 잠금, Compose/Custom Action, 완료·실패·취소를 재생한다. 화면의 DEMO DATA · FIXTURE 표시는 전체 시나리오에 적용된다.
- 점선은 예정 경로, 로봇 색상의 실선은 수신 pose 표본을 연결한 관측 궤적이다. 보라색 점선은 선택적으로 수신하는 Schedule itinerary의 spline knot를 연결한다. 차단 lane은 붉게 표시하며 최근 보고 시각을 상태 패널에서 확인할 수 있다.
- 마지막 유효 pose 기준 3초 초과는 STALE, 10초 초과 또는 한 번도 수신하지 않았으면 OFFLINE이다. 마지막 좌표는 흐리게 유지한다. 3초를 넘는 수신 공백은 이전 관측 궤적과 이어 그리지 않는다. HTTP 장애는 별도로 표시하고 마지막 화면에서 갱신을 멈춘 뒤 재연결한다.
- `FSM / RMF 비교 결과`를 펼치면 Codex 4의 `metrics.json`을 표시한다. 환경과 증거 분류는 원본대로 표시한다. 빈 값은 미측정이며 성공률은 0–1 비율이다.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/serve.py \
  --mode replay --recording /path/to/task-client-result.json \
  --provenance historical-fake --backend rmf \
  --benchmark /path/to/metrics.json
```

Replay는 Codex 3의 `events[]` 작업 리포트 또는 [정규화 JSONL](INTEGRATION.md#상태-데이터-계약)을 읽는다. 수집 환경에 맞게 `--provenance fixture|historical-fake|historical-isaac|historical-unknown`을 선택한다. `--speed 0.5`는 절반 속도다. L3 작업 파일에 pose가 없다면 지도 위 로봇은 OFFLINE이다.

그래프와 지도는 `--graph`, `--map`, `--level`로 지정한다. `--map`은 ROS map YAML과 그 YAML이 참조하는 8-bit binary PGM을 읽는다. 현재 협동3 `shop.yaml`에서 이미지 840×520, 해상도 0.05 m/px, 원점 `[-21,-13,0]`을 확인했다. 지도 픽셀은 월드 좌표에서 origin을 뺀 뒤 origin yaw의 역회전을 적용하고 해상도로 나눈다. 이미지의 세로축은 상단부터 시작하므로 `v = height - y_local/resolution`을 사용한다. 테스트 화면에서 사용한 기존 Fake graph의 지도 중첩은 좌표 변환 검증이다. 실측 정합은 미검증이다.

다음 명령은 기존 정비소 맵과 임시 Fake graph를 읽어 합성 위치·경로·closure를 재생한다.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/serve.py \
  --mode replay --provenance fixture --graph config/fake.graph.yaml \
  --recording tools/visualization/fixtures/shop-replay.jsonl \
  --map "$HOME/3rd_project_ws/src/repair_project/repair_navigation/maps/shop.yaml"
```

## Live Fake

기동 중인 격리 Fake 세션의 DDS 구현에 맞춰 전용 셸에서 실행한다. 아래 예시는 기본 Fast DDS 프로파일을 사용하는 경우다. ROS adapter와 observer의 DDS 도메인은 155, discovery는 LOCALHOST로 동일해야 한다. 이 서버는 155를 지정하며 상속된 DDS 네트워크 재설정 변수가 있으면 시작을 중단한다.

```sh
source /opt/ros/jazzy/setup.bash
env -u FASTRTPS_DEFAULT_PROFILES_FILE -u FASTDDS_DEFAULT_PROFILES_FILE \
  -u CYCLONEDDS_URI -u ROS_DISCOVERY_SERVER -u ROS_STATIC_PEERS \
  ROS_DOMAIN_ID=155 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  RMW_IMPLEMENTATION=rmw_fastrtps_cpp PYTHONDONTWRITEBYTECODE=1 \
  python3 tools/visualization/serve.py --mode live-fake --backend rmf --fleet repair \
  --map "$HOME/3rd_project_ws/src/repair_project/repair_navigation/maps/shop.yaml"
```

FSM 세션은 `--backend fsm`을 사용한다. 배너의 Backend는 실행자 설정값이다. 공식 Schedule visualizer의 격리된 포트가 준비되면 `--trajectory-port <port>`를 추가한다. 이 옵션에는 Python `websockets>=15`가 필요하다. 관측 전용 Isaac 절차는 [HANDOFF.md](HANDOFF.md)를 참고한다.

## 테스트

```sh
PYTHONPATH=tools/visualization PYTHONDONTWRITEBYTECODE=1 VIZ_HTTP_TEST=1 \
  python3 -m unittest discover -s tools/visualization/tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/tests/browser_smoke.py
```

HTTP 테스트는 loopback 바인딩 권한이 필요하다. 환경 변수 `VIZ_HTTP_TEST`를 생략하면 상태·입력 단위 테스트만 실행한다. 브라우저 테스트는 설치된 Chrome과 Python websockets를 사용한다. 테스트는 임시 프로필과 동적 loopback 포트를 사용하고 종료 시 서버와 브라우저를 정리한다.

## 2차 Live 및 Benchmark 연결

| 추가 옵션 | 입력 |
|---|---|
| `--control-status` | 협동3 overlay의 `/control/status`. 로봇, 작업, 장소 점유·예약 보고, 장비 단계, ESTOP. |
| `--task-topic /l3_task_state_updates` | L3 JSON envelope. 기본은 협동3의 `/repair_rmf/task_states`. |
| `--events-topic /benchmark/events` | 실제 producer 채널의 `std_msgs/msg/String` v1 JSON 이벤트. |
| `--pose-topic robot2=/cell_b/robot2/amcl_pose` | Fake 로봇 ID와 AMCL topic 매핑. |
| `--rmf-pose` | AMCL이 없는 L3 실험의 Fake model pose. Live Isaac에서는 사용할 수 없다. |
| `--locations /path/to/locations.yaml` | 장소와 정비소 구역 후보 rect. geometry 없는 구역은 그리지 않는다. |
| `--benchmark /path/to/output` | 폴더의 `metrics.json`, `comparison.csv`, `manifest.json` 또는 각 파일. 상단 Benchmark 링크에서 공식 결과와 실행 이력을 확인한다. |

Fleet 이름과 실행기의 graph를 전달한다. L3 실험 fleet은 `l3_fake`다. Backend 배지는 실행자가 지정한다. Core 등록과 위치 freshness, 관제, Schedule 연결을 각각 확인할 수 있다. Schedule visualizer는 격리된 네트워크 환경에서 실행하고 observer에 `--trajectory-port`로 해당 loopback 포트를 전달한다.

Replay는 기존 L3 입력에 더해 Codex 4 이벤트 JSONL 및 L2 `result.json`을 읽는다. L2 결과 옆 `observations.json`에 협상 관측이 있을 때만 표시한다. L2 파일은 최종 스냅샷으로 표시하며, 시계와 epoch가 섞인 Benchmark JSONL은 나눈 뒤 재생한다.

```sh
bash tools/visualization/scripts/probe_official_browser.sh "$HOME/rmf_ws/OpenRMF_Jazzy_Demo"
```

기존 Fake 시나리오와 함께 실행하는 방법은 [HANDOFF](HANDOFF.md)에 있다.
