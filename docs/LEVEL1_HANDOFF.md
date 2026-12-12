# RMF Level 1 재개 기록

2026-12-12 17:45 갱신 (이슈 #26, 협동3 저장소). PoC 6 을 Fake 기준으로 먼저 구현한 뒤, PoC 2 는 이동 명령 없이 관측 전용으로 PASS 했다. 이슈 #26 은 Level 1 이 PARTIAL 이므로 열어 둔다.

## 상태

| 단계 | 상태 | 근거 · 범위 |
|---|---|---|
| PoC 1 Fake 한 대 | PASS | 이전 세션의 E2E 5 · 단위 4 ([NEXT_STEPS](NEXT_STEPS.md)). 이번에는 재실행하지 않음 (adapter.py 무변경) |
| PoC 2 Isaac 상태 | PASS (관측 전용) | 측위 전 미등록, level · pose · footprint, 소스 중단, clock pause · reset 을 실측. 조건: clock reset 뒤에는 Nav2 재시작 필요 |
| PoC 3 Isaac 이동 | BLOCKED (미착수) | 2026-12-12 사용자 승인: 2026-12-13 Isaac PC 에서 진행. 이동 명령은 아직 낸 적 없음 |
| PoC 4 두 대 교통 | BLOCKED | 미착수 |
| PoC 5 정비소 graph | BLOCKED | 실측 없음. 기존 fake.graph.yaml(charge_A ↔ test_goal) 재사용 |
| PoC 6 move_backend | PARTIAL | Fake robot1 의 소환 · 복귀 · 비상정지만. 아래 '미검증' 참조 |

## 기준과 산출물

- 협동3: origin/main 908e88130dc70ef3e2b53c9cdd56e1a8024026df 에서 딴 브랜치 `feat-26-rmf-level1` (Draft PR https://github.com/CHOI-510/rokey10_b2_3rd_project/pull/28 , Refs #26). main 은 수정 · 병합하지 않았다.
- 이 저장소: https://github.com/CHOI-510/repair_rmf (public).
- PR #19 인터락: 관제가 목적지 try_acquire 후에만 RMF 요청. 도착 또는 정지(RMF 작업 종결 + move_to goal 없음 + pose 정지) 확인 전에는 예약을 풀지 않고, 그동안 로봇 동선 구역 잠금을 거절.

## 검증 결과 (PoC 6)

| 검사 | 결과 |
|---|---|
| 협동3 ./test.sh | PASS · 117개 (TF freshness 6개 포함) · repair_rmf 12개 |
| RMF 없는 호스트에서 빌드 + ./test.sh --smoke (기본 fsm, Fake 4대, T001 SUCCESS) | PASS |
| 컨테이너 --network none (TF 추가 · adapter 수정 뒤 17:26 재실행도 PASS): fsm 과 rmf 각각 소환 → 복귀 → 비상정지 정지 → 해제 후 도착 | PASS |

실행 기록은 협동3 브랜치의 `experiments/issue_026_rmf_backend/`. 원본 로그는 이 PC 의 ~/repair_rmf_ws/runtime/ 에만 있다 (Git 제외).

## 미검증 · 한계

- rmf 로 작업 전체 사이클(stock · tool_rack · lift tray)은 그래프에 없어 NOT TESTED. 다중 로봇 · 장비 fake 와의 동시 실행 · 작업 취소(E2E) · RMF 프로세스 중단 복구도 E2E 미검증 (취소와 정지 미확인 격리는 단위 테스트만).
- POC_PLAN 회귀 5(경로 중간 잠긴 구역): 우회 판단 없이 '동선 구역이 하나라도 잠기면 새 RMF 이동 보류'로 막는다. 실제 경로 · footprint 검증은 없다.
- 정지 확인은 amcl_pose 가 계속 나온다는 전제다. 실제 AMCL 은 정지 중 발행이 드물어 rmf 가 거절 · 격리될 수 있다. TF/odom 기반 확인이 필요하다.
- RMF 요청의 응답이 없으면 그 로봇은 격리된다. 로봇과 RMF 상태를 확인하고 관제를 재시작해야 풀린다.
- 관제 재시작 시 남아 있는 RMF 작업은 확인하지 않는다. RMF 도 함께 재시작한다.

## 다른 노트북에서 재현

필요: Ubuntu 24.04, Docker, git. /tmp 와 이 PC 의 로컬 이미지는 필요 없다. 호스트 APT 는 바꾸지 않는다.

~~~bash
mkdir -p ~/repair_rmf_ws/src && cd ~/repair_rmf_ws
git clone https://github.com/CHOI-510/repair_rmf.git src/repair_rmf
git clone -b feat-26-rmf-level1 https://github.com/CHOI-510/rokey10_b2_3rd_project.git coop
./src/repair_rmf/scripts/verify_control_backend.sh "$PWD/coop" "$PWD/runtime/e2e"   # 이미지 없으면 docker/Dockerfile 로 빌드
~~~

성공 기준: console.log 에 fsm · rmf 각각 PASS 4줄 (charge_B, charge_A, estop, resume). 2026-12-12 검증 PC 에서 docker/Dockerfile 로 새로 빌드한 이미지(repair-rmf:jazzy)로도 같은 8줄이 PASS 했다(다른 노트북에서는 아직 실행 안 함). RMF apt 버전은 고정할 수 없으므로 docker/Dockerfile 주석의 버전과 비교한다.

## PoC 2 재개 지점

### 2026-12-12 17:08–17:15 관측 (PARTIAL · 이동 명령 없음)

조건: 협동3 908e881 의 robot1 단독 · 장비 비활성 복사본, headless Isaac, 도메인 141, LOCALHOST, UDP loopback, RTX 스캔, Nav2 는 pc_a.launch.py (팔은 fake). cmd_vel 0건, navigate_to_pose goal 상태 0건.

| 항목 | 관측 |
|---|---|
| /clock | 연속 진행, 역행 0, wall 104.7 Hz, sim 이 wall 보다 약 1.8배 빠름. 발행자 1 (RELIABLE/VOLATILE) |
| scan | frame laser, sim 10 Hz (wall 17.9 Hz), 3200 beam 중 유효 2771, 0.40–38.86 m, BEST_EFFORT |
| odom · odometry/filtered | frame odom, 수신 정상 (wall 104.5 · 53.3 Hz) |
| TF | odom→base_link (clock 대비 -0.017 s) · map→odom (+0.317 s, transform_tolerance) · map→base_link = (-15.498, -7.717, yaw 1.575) |
| lifecycle | map_server · amcl · controller_server · planner_server · bt_navigator · velocity_smoother · collision_monitor 모두 active |
| 초기 위치 | set_initial_pose (-15.5, -7.7, 1.571) 적용 로그 확인 |
| use_sim_time | amcl · ekf · move_to_server · controller_server 모두 true |
| amcl_pose | frame map, RELIABLE/TRANSIENT_LOCAL. 정지 중에는 시작 때 1건(stamp 7.04 s)뿐이고 이후 주기 발행 없음 |
| request_nomotion_update | 1초 간격 10회 호출 → 새 amcl_pose 10건. 위치 변화 1 cm 미만 |

판정과 영향:

- amcl_pose 가 더 안 오는 것은 DDS 장애가 아니라 AMCL 이 정지 중 갱신하지 않기 때문이다.
- 이 문제는 아래 17:21 관측 전에 TF 위치 소스(pose_source:=tf · rmf_pose_source:=tf)로 해결했다. request_nomotion_update 주기 호출은 쓰지 않는다.
- 좌표는 설정한 초기 위치와 약 1.7 cm 차이일 뿐, 장면의 실제 pose 와 대조하지 않았다 (NOT TESTED).
- 이 시점의 NOT TESTED 중 일부는 아래에서 확인했다. --physics-lidar (RTX 스캔이 나와 비교하지 않음).

원본 결과(JSON · 로그)는 이 PC 의 ~/repair_rmf_ws/runtime/poc2c/ 와 evidence/poc2/ 에만 있다. 협동3 experiments/ 에는 이 관측의 Run 을 만들지 않았다.

### 2026-12-12 17:21–17:25 TF 위치 소스 · RMF 관측 전용 등록 (이동 명령 없음)

조건: 위와 같은 robot1 스택 + 컨테이너의 rmf_traffic_schedule · adapter(pose_source:=tf, observe_only:=true, fake.graph/fleet, wall time).

| 항목 | 결과 |
|---|---|
| 등록 | REGISTERED robot1 pose (-15.4984, -7.7159, yaw 1.5738), map L1 |
| 갱신 | fleet state 1초 주기, commission direct · dispatch · idle 모두 false |
| 장면 실제 위치 (USD /World/robot1/base_link) | (-15.5, -7.7, 1.5708) → TF 와 차이 1.6 cm · 0.17° (AMCL 과 독립) |
| locations.yaml charge_A | (-15.5, -7.7, 1.570796) → 일치 (차이 1.6 cm) |
| scan–지도 정합 | 2304점 중 0.10 m 이내 96.1%. x +0.3 m → 59.3%, y +0.3 m → 58.1%, +3° → 74.3% |
| Isaac 일시정지 6초 (SIGSTOP) | 1.08초 뒤 clock_stopped, 재개 0.08초 뒤 fresh |
| EKF 종료 | 0.26초 뒤 tf_stale |
| 이동 | cmd_vel 0건 · move_to goal 0건 (20초 관측 구간) |

판정 PARTIAL 인 이유:

- footprint 불일치: Nav2 footprint ±0.52 × ±0.42 m (외접 반경 0.67 m), fake.fleet.yaml 은 footprint 0.3 · vicinity 0.5.
- clock reset 과 '초기 측위 전 미등록'은 단위 테스트만 했다.
- stale 동안에도 RMF fleet state 는 마지막 위치를 새 시각으로 계속 발행한다. adapter 는 갱신을 멈추지만 (비관측 모드에서는 direct task 도 끔) fleet state 소비자는 이를 최신으로 보면 안 된다.
- 협동3 관제의 rmf_pose_source:=tf 는 단위 테스트만. Isaac 에서는 adapter 쪽만 확인했다 (판정 클래스는 같은 내용).

관측 중 고친 것: 등록 직후 update_handle.more() 가 None 이라 observe_only 에서 adapter 가 죽던 문제. 컨테이너 ↔ 호스트 DDS 는 --network host 만으로는 수신이 안 됐고 --pid host --ipc host 를 더해야 했다.

### 2026-12-12 17:35–17:44 stale 표시 수정 · PoC 2 판정 (이동 명령 없음)

새 클론에서 아래 '재현' 블록을 ROS 를 source 하지 않은 셸에 그대로 실행해 확인했다(17:36 첫 실행에서 빠져 있던 source 와 순서를 고친 뒤).

| 시험 | 관측 |
|---|---|
| 측위 전 미등록 (set_initial_pose: false) | 25초 동안 not_localized · 미등록. /robot1/initialpose 발행 2.4초 뒤 등록 |
| Isaac 일시정지 8초 | 1.06초 clock_stopped → 1.47초 fleet state offline. 재개 0.06초 fresh, 0.5초 안에 idle |
| 관제 rmf_pose_source:=tf (RmfIo 관측만) | 1.0초 clock_stopped(pose None), 재개 뒤 fresh |
| clock reset (Isaac 만 재시작) | offline → sim clock 역행 후 not_localized · offline 유지 |
| reset 뒤 initialpose 만 | 복구 안 됨: AMCL 이 reset 전 TF buffer 때문에 scan 을 버림 |
| reset 뒤 Nav2 재시작 + initialpose | adapter 재시작 없이 2.6초 뒤 fresh · idle |
| footprint | fleet 0.67 · vicinity 0.87 (Nav2 외접 반경 0.6685). 설정 · 단위 테스트 확인 |
| pose 오차 (장면 실제 위치 대비) | set_initial_pose 시 1.6 cm, initialpose(분산 0.25 m²) 뒤 6.7–6.9 cm (이동 없이 1회 갱신) |

위 17:25 표의 '판정 PARTIAL 인 이유' 중 footprint · 미실측 · stale 표시는 이 절에서 해결했다. PASS 는 관측 전용 범위다. 일시정지 시험 중 한 번, 관제 관측 프로세스가 시작하는 순간 adapter 에 0.1초짜리 tf_stale → offline 이 있었다. 이동 중이면 작업이 취소되므로 PoC 3 전에 확인한다. 협동3 관제 노드 전체를 Isaac 에 붙인 시험과 이동은 하지 않았다.

### PoC 3 승인과 시작 조건

2026-12-12 사용자가 PoC 3(robot1 Isaac 이동)을 2026-12-13 Isaac PC 에서 진행하도록 승인했다. 범위는 robot1 단독이며 실 장비는 제외다. 이동 명령을 켜기 전에 [NEXT_STEPS 의 TODO 1](NEXT_STEPS.md) 관측(순간 tf_stale), TODO 2(clock reset 절차), TODO 3(use_sim_time · timeout · fleet/graph)을 확인한다. observe_only 를 끄는 것은 그 뒤다.

### 재현 (위에서부터 순서대로)

필요: ~/isaacsim, Docker, ROS 2 Jazzy + nav2_bringup · robot_localization (호스트). 먼저 '다른 노트북에서 재현'의 clone 두 줄로 작업 공간(src/repair_rmf, coop)을 만든다. 모든 명령은 작업 공간 루트에서 실행한다. 이동 명령은 없다.

~~~bash
source /opt/ros/jazzy/setup.bash
colcon --log-base runtime/coop/log build --base-paths coop --build-base runtime/coop/build --install-base runtime/coop/install
./src/repair_rmf/scripts/prepare_isaac_robot1.sh coop HEAD runtime/isaac_robot1
./src/repair_rmf/scripts/isaac_stack.sh up runtime/isaac_robot1 runtime/coop/install runtime/poc2
sleep 30
(source src/repair_rmf/scripts/env_poc.sh && ./src/repair_rmf/scripts/probe_robot1.py --seconds 20 --out runtime/poc2/probe.json)
~~~

RMF 관측 전용 등록 · 일시정지 시험:

~~~bash
mkdir -p runtime/rmfc
docker build -t repair-rmf:jazzy src/repair_rmf/docker
O="$PWD/src/repair_rmf/tools/observe"; U="--user $(id -u):$(id -g) -e HOME=/tmp"
docker run --rm $U -v $PWD/coop:/coop:ro -v $PWD/src/repair_rmf:/rmf:ro -v $PWD/runtime/rmfc:/out -v $O/rmfc_build.sh:/b.sh:ro --entrypoint bash repair-rmf:jazzy /b.sh
docker run -d --name repair-rmf-observe --network host --pid host --ipc host $U -v $PWD/coop:/coop:ro -v $PWD/src/repair_rmf:/rmf:ro -v $PWD/runtime/rmfc:/rmfc:ro -v $PWD/runtime/poc2:/out -v $O/observe.sh:/o.sh:ro -v $O/observe.py:/observe.py:ro -v $O/fleet_ws.py:/fleet_ws.py:ro --entrypoint bash repair-rmf:jazzy /o.sh
sleep 20
docker exec repair-rmf-observe bash -c 'source /opt/ros/jazzy/setup.bash; source /rmf/scripts/env_poc.sh; timeout 40 python3 /observe.py'
./src/repair_rmf/tools/observe/pause_test.sh runtime/poc2
~~~

종료:

~~~bash
docker rm -f repair-rmf-observe
./src/repair_rmf/scripts/isaac_stack.sh down runtime/isaac_robot1 runtime/coop/install runtime/poc2
~~~

--pid host --ipc host 를 빼면 컨테이너가 호스트 토픽을 받지 못한다. isaac_stack.sh up 을 감싼 작업을 중간에 중지하면 Isaac 도 종료될 수 있다. 장면 실제 위치는 tools/observe/gt.py 를 Isaac 의 pxr(extscache/omni.usd.libs) 환경에서 실행한다. 남은 일은 [NEXT_STEPS 의 TODO](NEXT_STEPS.md)를 본다.
