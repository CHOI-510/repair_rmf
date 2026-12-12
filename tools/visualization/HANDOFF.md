# 12월 18일 시연 인수인계

## 기준

- repair_rmf 원격 HEAD `564c44079486e7fce3ea0822ba70bdafc59d9628`
- 협동3 원격 `feat-26-rmf-level1` `aadd520012ce6c6515374e33e7d54c4603d1cc24`
- Alpha OpenRMF_Jazzy_Demo 로컬 `e371435`
- 입력 계약 확인 시 Codex 3 `3cada25584e95b7c75731daa7ec9f1825a92dab1`, Codex 4 `4cc869ddb673dbde062535f7b1ceb23b086d42be`

## 시연 순서

1. [README](README.md)의 Fixture로 교통 및 Compose 흐름을 재생한다. 기본 주소는 `http://127.0.0.1:8155`. `--speed 0.5`로 발표 시간을 확보할 수 있다.
2. 다른 탭 또는 다른 포트에서 정비소 지도 Replay를 띄운다. 임시 Fake graph/합성 pose 분류를 설명한다.
3. Codex 3 task-client 결과와 Codex 4 metrics를 각각 Replay 및 비교 탭에 입력한다. 통합 시나리오 전체의 실측 결과로 확대 해석하지 않는다.
4. 운영에 사용할 실시간 입력이 준비된 경우에만 Live로 전환한다. HTTP 연결, 각 pose의 나이, 작업 booking 상태, Schedule itinerary는 각각 확인한다. 민감정보와 원본 로그는 공유하지 않는다.

## 이후 Live Isaac

Isaac 팀이 독립 세션을 준비한 다음 observer만 연다. 지금은 Isaac, GPU, 실 장비를 기동하지 않았다. robot1 map→base_link와 초기 `/robot1/amcl_pose`, `/clock`을 확인하고 graph의 level과 waypoint 좌표를 대조한다. Isaac과 관측 프로세스가 같은 고립 도메인 155, LOCALHOST, RMW에 있어야 한다. 기존 검증은 도메인 141의 별도 기록이다. tf freshness에는 기존 `repair_rmf.tf_pose.attach()`를 사용한다. `repair_rmf` 패키지가 import 가능하도록 기존 설치 overlay를 source하거나 이 저장소 루트를 PYTHONPATH에 추가한다.

```sh
source /opt/ros/jazzy/setup.bash
env -u FASTRTPS_DEFAULT_PROFILES_FILE -u FASTDDS_DEFAULT_PROFILES_FILE \
  -u CYCLONEDDS_URI -u ROS_DISCOVERY_SERVER -u ROS_STATIC_PEERS \
  ROS_DOMAIN_ID=155 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  RMW_IMPLEMENTATION=rmw_fastrtps_cpp PYTHONPATH="$PWD:${PYTHONPATH:-}" \
  PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/serve.py \
  --mode live-isaac --backend rmf --fleet repair --robots robot1 --level L1 \
  --map "$HOME/3rd_project_ws/src/repair_project/repair_navigation/maps/shop.yaml" \
  --graph /path/to/verified-isaac.graph.yaml
```

계획이 공급되는 경우에만 표시된다. `--trajectory-port`는 격리된 Schedule visualizer가 준비되었을 때 추가한다. adapter는 관측 전용으로 유지한다. clock 정지 및 reset 후에도 초기 측위와 TF freshness를 다시 확인한다. 종료 후 이 관측 프로세스가 사라졌는지 확인한다.

## 무거운 실행 재개 조건

Benchmark 측정과 시간을 분리한다. Alpha의 고정 Docker 이미지와 기존 install을 재사용한다. Alpha 문서의 host-network 명령은 현재 155 실행과 직접 섞지 않는다. 포트, Compose/project 이름, 노드·컨테이너 이름, 외부 workspace, runtime 경로를 분리한 이후 공식 Office 전체 검증이 필요할 때 다음 순서로 해당 저장소의 옵션을 확인한다.

```sh
cd "$HOME/rmf_ws/OpenRMF_Jazzy_Demo"
./scripts/run_demo.sh --help
./scripts/validate.sh --help
```

Schedule instance 하나, 기존 CPU headless Office 환경, 별도 localhost API/Dashboard/trajectory 포트와 동일 ROS domain 및 clock이 필요하다. 프로젝트 고유 Docker 격리를 먼저 준비하고 Alpha 체크아웃의 `docs/RMF_WEB.md`의 `server_uri`와 bundle 점검을 적용한다. 준비된 분리 세션이 없으면 보조 창 Fixture와 Replay를 사용한다.

정비소 실제 주행 graph, 교차 협상 및 장비 상태의 전체 수집, 공식 Web의 live 정비소 연동, Isaac은 추가 확인이 필요하다. 현재까지의 검증과 실패 이력은 [REPORT](REPORT.md)에 있다.

## 2차 CPU/Fake 재현

시작점은 `85d8dca`. 참조 원격은 L1 `f92cda7`, L2 `c1947fd`, L3 작업 `3cada25`, Benchmark `4cc869d`. runner는 임시 사본의 domain guard, 로컬 포트, 관측 배선만 조정해 재사용했다. 다른 worktree나 프로젝트 소스에 쓰지 않았다.

```sh
source /opt/ros/jazzy/setup.bash
source /path/to/existing/combined-install/local_setup.bash
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
python3 tools/visualization/tests/core_live.py control \
  --source /path/to/pinned/fake_probe.py --out /path/to/runtime/control
python3 tools/visualization/tests/core_live.py l2 \
  --source /path/to/pinned/tools/l2/verify.py --out /path/to/runtime/disjoint
python3 tools/visualization/tests/core_live.py l3 \
  --source /path/to/pinned/tools/l3/task_management/verify_fake.sh --out /path/to/runtime/l3
```

새 런타임 디렉터리를 선택한다. Schedule WS·closure 검증에는 분리된 컨테이너에서 L2에 `--scenario lane-closed --trajectory-port 18556`을 추가한다. 이번 검증은 기존 Jazzy API 이미지에 `--network none`을 사용했고, 호스트 Jazzy 설치·combined overlay·공유 라이브러리를 읽기 전용으로 마운트했다. 브라우저가 있는 호스트에서 `--browser`는 실제 Core 등록과 완료 렌더링을 확인한다.

### Isaac 관측 및 진단

앞의 Live Isaac 명령에 관제 overlay가 있으면 `--control-status`, 지도 후보 검토가 필요하면 `--locations`를 추가한다. 같은 RMW와 155/LOCALHOST에서 observer를 준비한 호스트나 동일 격리 Docker namespace에 실행한다. Docker에서 브라우저 접속을 열 때는 호스트 loopback만 게시한다. Isaac은 기존 시뮬레이션의 관측 전용 구성을 유지한다.

```sh
ros2 topic info /clock --verbose
ros2 topic info /robot1/tf --verbose
ros2 topic info /robot1/tf_static --verbose
ros2 topic info /robot1/amcl_pose --verbose
ros2 topic info /fleet_states --verbose
ros2 topic info /repair_rmf/task_states --verbose
ros2 topic info /rmf_traffic/participants --verbose
curl -fsS http://localhost:8155/api/state
```

Fleet 이름, 기존 graph·map level, ROS namespace를 대조한다. pose 수신 실패 시 초기 측위, TF frame, sim clock 진행을 확인한다. Reset 뒤 새 초기 측위와 TF가 필요하다. Tasks만 비어 있으면 relay destination 및 envelope를 확인한다. Schedule RETRYING은 visualizer와 Schedule 연결 및 port/level을 확인한다. observer는 Ctrl+C로 끝내고, 시험 시에는 자체 runner가 시작한 프로세스만 정리한다.
