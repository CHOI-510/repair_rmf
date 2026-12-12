# repair_rmf PoC 구현 및 검증 계획

이 문서의 신규 패키지·런치·인자는 구현 예정 이름이다. 아래 예시는 각 단계가 구현된 이후 테스트할 때 사용한다. 기존 기능과 근거는 [기술 보고서](REPORT.md)에 있다.

## 공통 실행 조건

- Demo 재실행이 필요할 때만 독립 Demo 셸에서 `./scripts/validate.sh office --domain 141`, 또는 `./scripts/run_demo.sh office --headless --domain 141`와 `./scripts/dispatch_task.sh office patrol --domain 141 --rounds 1`를 사용한다. Web은 `RMF_ROS_DOMAIN_ID=141 ./scripts/rmf_web.sh up`과 일치. Phase 2의 도메인 147 증거는 그대로 보존한다.
- PoC 셸에서 기존 Jazzy 및 협동3 install을 source하고 별도 repair_rmf install을 overlay. `setup_env.sh` 실행은 기존 워크스페이스 재빌드를 동반하므로 isolated PoC 실행에는 기존 install을 source한 뒤 명시적으로 domain/RMW를 설정한다. `export ROS_DOMAIN_ID=141 RMW_IMPLEMENTATION=rmw_fastrtps_cpp ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`는 Isaac PoC의 호스트 쪽 시작 설정. 독립 fake의 mock/실 Jazzy도 동일 profile로 먼저 검증. 실 통합은 팀 배정 136과 유선 프로파일, 별도 통합 시간대를 사용한다.
- 매번 `ros2 node list`, `ros2 topic info /clock --verbose`, `ros2 action info /robot1/move_to`와 relevant socket/Docker 목록으로 기존 세션 및 writer 확인. Fake에서는 wall time 사용. Isaac에서는 시뮬레이션 측 clock과 tf 일치 확인. 보고 지표는 로봇 ID, 위치 기준, task ID/phase, action UUID/status, cancel 단계, map 및 graph 버전, RMW/도메인, 프로그램 종료와 잔존 확인.
- 지정 이동용 공식 CLI는 `ros2 run rmf_demos_tasks dispatch_go_to_place -F repair -R robot1 -p <waypoint>`이며 sim이면 `--use_sim_time` 추가. 실제 스키마 기준 `one_of`와 로봇 지정 확인. Demo CLI가 없는 배포는 별도 `task_client`를 구현 뒤 사용한다.
- 각각 기존 관제와 ROS daemon 혼입 여부를 기록한다. 테스트 중 기존 팀 프로세스는 종료하지 않는다. 완료 증거는 TASK COMPLETED와 실제 이동/정지 위치 양쪽을 보존한다.

## 단계와 중단 조건

| 단계 / 우선순위 | 파일 및 실행 | 성공 기준 / 실패 복구 |
|---|---|---|
| 1 Fake 한 대 / P0 | `fleet_adapter.py`, `pose_source.py`, `move_to_client.py`, `task_client.py`, `fleet.yaml`, `fake.graph.yaml`, `repair_rmf.launch.py`, `test_fake_actions.py`. `ros2 launch repair_bringup robot.launch.py ns:=robot1 use_fake:=true` 및 예정 `ros2 launch repair_rmf repair_rmf.launch.py profile:=fake robots:=robot1` 후 지정 go-to. `ros2 topic echo /robot1/amcl_pose`. | 가짜 pose와 graph merge 이후 한 대 표시, 지정 로봇만 goal, 위치 이동/결과→완료. fail_rate=1, mock hang, 지연 goal 수락, 취소 및 새 goal 경쟁을 따로 시험. FakeMoveTo는 경쟁 goal 수락과 직선 이동으로 실 Nav2/교통/장비 정지 대용이 아님. 실패 시 테스트 goal drain, action 결과와 id 대조 후 fake 세션만 재시작. |
| 2 Isaac robot1 상태 / P0 | `config/isaac_robot1.yaml`과 pose 로깅. `ROS_DOMAIN_ID=141 isaacpjt/repair_shop/run_isaac.sh`, `ros2 launch repair_bringup pc_a.launch.py robots:=robot1 fake_manip:=true`, 예정 adapter `profile:=isaac robots:=robot1 commands_enabled:=false`. `ros2 topic info /robot1/amcl_pose --verbose`, `ros2 topic echo /robot1/amcl_pose --once`, `ros2 run tf2_ros tf2_echo map base_link --ros-args -r /tf:=/robot1/tf -r /tf_static:=/robot1/tf_static`. | 초기 측위 전 미등록, 올바른 level/pose 및 footprint, 소스 중단 시 연결 상실 감지, clock pause/reset 재동기화. 움직임은 명령 연결 없이 초기 자세 변경 등 검증된 시험 수단으로 확인. 실패 시 commands disabled 유지, clock/TF/QoS/좌표 계측 후 복구. |
| 3 Isaac robot1 이동 / P0 | `move_to_client.py` 결과와 중단 검증, `test_move_stop.py`, `isaac_robot1.graph.yaml`. 안전이 확인된 구간에서 예정 commands_enabled 활성 뒤 지정 go-to CLI `--use_sim_time`. `ros2 action info /robot1/move_to`, `ros2 topic echo /robot1/navigate_to_pose/_action/status`, TF 및 filtered odom 저장, 취소 CLI `ros2 run rmf_demos_tasks cancel_task --task_id <task_id>`. | 같은 robot/activity/ROS UUID가 실제 pose 이동·정차와 RMF 완료로 닫힘. Cancel ACCEPT→하위 terminal→정지 순, 장애/실패는 성공과 구별. 실패 시 stop 확정 전 신규 goal 금지, 격리된 안전 복구만 허용. |
| 4 robot1·2 교통 / P1 | `route_policy.py`, `tests/test_crossing.py`, `two_robot.graph.yaml`, `fleet.yaml`. PC A `robots:=robot1,robot2`, 어댑터도 동일 두 대, 동일 fleet. 두 지정 요청을 연달아 송신, conflict corridor 반대 방향·교차·동일 목적지·우회 및 교착 상황 비교. Schedule conflict/양보 이유/pose 및 planned lane 기록. | 물리적 경쟁 경로에서 순서/양보가 관측되고, 통로 동시 점유와 충돌이 없고 두 작업 모두 완료. YIELDING은 원인 신호를 증명한 경우만 채택. 없으면 상태표시 보류. 비교 경로와 충분한 반복, 시간·footprint 여유 필수. 실패 시 단일 로봇으로 복귀, 필요한 corridor·Nav2 keepout 또는 path 계약 결정. |
| 5 실 정비소 graph / P1 | `maps/repair_shop.building.yaml`, 생성 `maps/repair_shop.graph.yaml`, `config/transforms.yaml`, `tests/test_graph_alignment.py`, 계측표. `traffic-editor`로 편집하고 `ros2 run rmf_building_map_tools building_map_generator nav maps/repair_shop.building.yaml maps/generated`로 그래프를 생성한다. 생성한 그래프를 FleetConfiguration이 읽는지 smoke. RViz에서 `shop.yaml`과 기준점·lane·waypoint·swept zone 겹침 확인. | charge_A–D, stock/tool_rack, lifted trays, 대기/회수 위치와 이름 정합, 현장 pose/yaw·교차로/공용 통로·좌표 잔차/footprint 검증. 임시 좌표 및 geometry 없는 장비 구역은 운영에서 제외. 실패 시 검증된 부도만 유지하고 임의 좌표에 주행 명령 금지. |
| 6 RmfBackend 연결 / P1, 별도 PR | 최신 main에서 별도 feature 브랜치. 후보 `repair_control/.../move_backend.py`와 안전 gate를 위한 `reservations.py`, `equipment.py`, `control_node.py`, 필요한 launch 옵션/테스트. `repair_interfaces` 유지. `ros2 run repair_control control_node --ros-args -p move_backend:=rmf -p db_path:=<독립DB>` 및 예정 adapter. 동일 시나리오 fsm(=reservations)/RMF 양쪽 및 아래 회귀 조건 수행. | 방식 A 중심. 목적지 예약, 통과 권한, 스톱 증거, 늦은 결과, DB/GUI/재고/장비 상태 보존. RMF 선택 시 준비/권한 불명은 fail-closed. 실패 시 신규 intake 정지, RMF goal/task terminal과 실제 정지 및 예약 정합 확인 뒤 fsm으로 재기동, RMF가 없어도 기존 빌드/가동 가능. |
| 7 4대 통합 / P2 | `fleet.yaml` charger·footprint 및 graph, `tests/test_maintenance_flow.py`. PC A robots 네 대, PC B 관제 및 GUI, PC C Detect; 141 단독 이후 승인된 136 통합. 기존 작업자 GUI의 부품·공구 WorkRequest→WorkDone→동일 로봇 회수, 기존 PickPlace/Detect 및 장비 기능을 단계별 비교. | 모든 이름/목표/네임스페이스 ID 일치, 분산 DDS와 sim_time 안정, 차량/지게차 실제 경로·정지 게이트 통과 후에만 해당 범위 운영. 실패 시 안전 정지 후 검증된 로봇 수/경로 또는 기존 fsm 모드로 복귀. Custom Action/Compose 확장은 후속. |

## 회귀 테스트 설계

테스트 단계 구분은 단위·ROS Fake·Isaac 시뮬레이션이다. 현재 `test_zones.py:44–109`, `test_robot_client.py:65–137`, `test_scenario.py:37–176`, `test_recovery.py:17–70`의 통과와 실제 Isaac 정지는 독립 증거다.

| 번호 | 재현과 기대 결과 | 필요한 증거 |
|---|---|---|
| 1 | 장비 holder가 목적지 zone 잠금. 목표 RMF 요청 및 MoveTo 0건. 안전하지 않은 wait 이동도 0건. | 단위 + ROS Fake, 요청 카운트 |
| 2 | 대상 zone unlock 후 대기 1건만 정상 발행. 동일 요청의 중복 큐잉 없음. | 단위 + ROS Fake, UUID |
| 3 | zone 장소를 먼저 예약하거나 구간 권한 확보 후 장비 입고/작업 요청. `accepted=false` 및 EquipmentTask 미발행. | 단위 + ROS Fake |
| 4 | 주행 중 장비가 같은 구간 lock 시도. 실제 위치 진입여부와 상관없이 통과 권한을 확인하고 거절. lock 경쟁 양순서를 재현. | 경쟁 단위 + Isaac 로그 |
| 5 | 목적지 밖, 경로 중간 locked zone. Nav2 우회 가능 경로와 우회 불가 경로를 시험. 안전하지 않으면 발행 거절 또는 권한 있는 구간에서 정지하며 침범 0. geometry 미정 구역도 차단. | Isaac 경로/footprint, zone overlay |
| 6 | action 실행 중 cancel. cancel 응답만으로 성공 판정하지 않고 하위 Nav2 terminal과 odom/TF 정지 구간 확인. | ROS Fake late accept + Isaac 정지 |
| 7 | cancel ACK 뒤 실제 정지 지연/응답 유실. 예약과 장비 인터락 유지, 정지 확인 후 이탈한 부분만 해제. | 단위 fault injection + Isaac |
| 8 | RMF 실패·취소·타임아웃. FSM이 도착·집기·재고 성공 처리하지 않고 기존 실패/복구 흐름 유지. | 단위 + ROS Fake/Isaac 실패 |
| 9 | pose timestamp 오래됨, 초기 측위 없음, 틀린 frame, clock reset. 신규 이동 0건, 현재 구간 quarantine. 정차 정상과 stale 구분. | ROS Fake 시간 주입 + Isaac pause |
| 10 | Schedule/adapter/status 연결 끊김 또는 오래된 결과. 성공 0건, 중복 자동 재발행 0건, epoch 검증. | 단위 + ROS Fake 프로세스 종료 |
| 11 | 기본 fsm(=reservations)에서 `./test.sh`와 Fake smoke. 취소/비상정지, stay, 재고 및 기존 장비 단위 결과 유지. | 이번 기준 77개·T001 통과, PoC 6에서 반복 |
| 12 | RMF 패키지 없는 깨끗한 Jazzy에서 빌드·Fake 실행. import가 기본 경로를 막지 않음. | 이번 기준 11개 패키지·T001 통과, PoC 6에서 반복 |
| 13 | 같은 목적지에 두 로봇. 목적지 owner 1개 및 wait/park 규칙 보존, 기존 owner 해제 뒤 다음 이동. | 단위 + ROS Fake |
| 14 | RMF 이동 중 `/control/estop`. 단일 Stop, 실제 정지, 기존 팔/장비 정지 경로 유지, 해제 전 재출발 없음. 해제와 결과의 순서 경쟁도 재현. | ROS Fake + Isaac 정지·재개 trace |
| 15 | 같은 로봇에 두 요청/모드 전환/늦은 수락. 실제 동시 MoveTo 0건, 권한·epoch만 바뀐 뒤 신규 전송. | Mock/ROS Fake + Isaac |

## 기록과 검토 순서

PoC 1–3에서 ROS Action 계약과 연결·취소를 먼저 확인한다. PoC 4–5의 통로·정합·장비 실측이 PoC 6 운영 범위를 결정한다. 보고할 차단 요인은 차량/지게차 실제 motion 부재, 미측량 형상, stale/정지 증거 부재, Nav2 경로와 RMF lane의 불일치, 혼합 DDS 미검증, Web Task 상태 손실이다. 관제 이동 기본값은 fsm(reservations는 별칭, PR #28 병합 전 main의 이름은 reservations)을 유지하며 12월 14일 1차 통합에 RMF 의존성이나 변경을 포함하지 않는다.
