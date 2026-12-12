# RMF Level 1 재개 기록

2026-12-12 17:15 갱신 (이슈 #26, 협동3 저장소). PoC 6 을 Fake 기준으로 먼저 구현한 뒤, PoC 2 는 이동 없이 관측만 했다. 이슈 #26 은 Level 1 이 PARTIAL 이므로 열어 둔다.

## 상태

| 단계 | 상태 | 근거 · 범위 |
|---|---|---|
| PoC 1 Fake 한 대 | PASS | 이전 세션의 E2E 5 · 단위 4 ([NEXT_STEPS](NEXT_STEPS.md)). 이번에는 재실행하지 않음 (adapter.py 무변경) |
| PoC 2 Isaac 상태 | PARTIAL | 이동 없는 관측 통과. 소스 중단 · clock pause/reset · 좌표 실측 · RMF 등록은 미검증 |
| PoC 3 Isaac 이동 | BLOCKED | PoC 2 남은 항목과 pose freshness 수정 필요. 이동 명령은 낸 적 없음 |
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
| 협동3 ./test.sh | PASS · 111개 |
| RMF 없는 호스트에서 빌드 + ./test.sh --smoke (기본 fsm, Fake 4대, T001 SUCCESS) | PASS |
| 컨테이너 --network none: fsm 과 rmf 각각 소환 → 복귀 → 비상정지 정지 → 해제 후 도착 | PASS |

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
- 현재 adapter.py(pose_timeout 1 s)와 협동3 rmf_backend.py(1.5 s)는 amcl_pose 신선도를 요구하므로 정지한 실 AMCL 에서는 등록 · 이동이 거절된다. PoC 3 전에 TF(map→base_link) 기반 pose 로 바꾸거나 request_nomotion_update 를 주기 호출한다. TF 시각만 새것이어도 scan 정합이 갱신된 것은 아니므로 함께 감시할 것을 정해야 한다.
- 좌표는 설정한 초기 위치와 약 1.7 cm 차이일 뿐, 장면의 실제 pose 와 대조하지 않았다 (NOT TESTED).
- NOT TESTED: 소스 중단 감지, clock pause/reset 재동기화, RMF 관측 전용 등록, scan–지도 정합, --physics-lidar (RTX 스캔이 나와 비교하지 않음).

원본 결과(JSON · 로그)는 이 PC 의 ~/repair_rmf_ws/runtime/poc2c/ 와 evidence/poc2/ 에만 있다. 협동3 experiments/ 에는 이 관측의 Run 을 만들지 않았다.

### 재현

~~~bash
# ~/isaacsim 필요. 장면 USD 는 협동3 git 에 포함
colcon --log-base runtime/coop/log build --base-paths coop --build-base runtime/coop/build --install-base runtime/coop/install
./src/repair_rmf/scripts/prepare_isaac_robot1.sh coop HEAD runtime/isaac_robot1
./src/repair_rmf/scripts/isaac_stack.sh up runtime/isaac_robot1 runtime/coop/install runtime/poc2
source /opt/ros/jazzy/setup.bash && source src/repair_rmf/scripts/env_poc.sh && ./src/repair_rmf/scripts/probe_robot1.py --seconds 20 --out runtime/poc2/probe.json
./src/repair_rmf/scripts/isaac_stack.sh down runtime/isaac_robot1 runtime/coop/install runtime/poc2
~~~

up 은 끝날 때까지 기다린다. 중간에 감싼 작업을 중지하면 Isaac 도 함께 종료될 수 있다. 다음 순서는 pose 소스 수정 → 남은 NOT TESTED → 승인 후 PoC 3 이동이다.
