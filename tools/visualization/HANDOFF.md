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

남은 작업은 실제 협동3 Fake fleet와의 연동, Codex 2 실시간 수집 연결, 공식 Web 브라우저 로그인 및 정비소 연동, verified Isaac graph와 관측 확인이다. 현재까지의 검증과 실패 이력은 [REPORT](REPORT.md)에 있다.
