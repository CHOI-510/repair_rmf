# Traffic Negotiation 최소 재현 보고서

## 1. 실행 환경

- 브랜치 / worktree: `agent/negotiation-repro` (`tools/negotiation_repro/` 전용)
- 컨테이너 이미지: `repair-rmf:jazzy` (`9b04c567fa22`, CPU 전용, `--network none`)
- 설치된 RMF 패키지 버전:
  - `ros-jazzy-rmf-fleet-adapter` `2.7.2`
  - `ros-jazzy-rmf-fleet-adapter-python` `2.7.2`
  - `ros-jazzy-rmf-traffic` `3.3.3`
  - `ros-jazzy-rmf-traffic-msgs` `3.3.1`
  - `ros-jazzy-rmf-traffic-ros2` `2.7.2`
- ROS 환경: `ROS_DOMAIN_ID=157`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, `RMW_IMPLEMENTATION=rmw_fastrtps_cpp`, wall time (Isaac Sim / GPU 미사용)

## 2. 검증 결과 요약

| 목표 항목 | 판정 | 실측 근거 |
|---|---|---|
| 실제 RMF Schedule participant 2개 | PASS | `robot1` (participant ID `0`), `robot2` (participant ID `1`), 소유자 `repair_repro` |
| 시간상 충돌하는 itinerary 구성 | PASS | `robot2` (`plan=0, ver=0`): `[-4, 0] → [0, 0] → [4, 0]` / `robot1` (`plan=0, ver=0`): 동일 시간 구간 `[4, 0] → [0, 0] → [-4, 0]` |
| `NegotiationNotice` 관측 | PASS | `1건` (`conflict_version=0`, `participants=[0, 1]`) |
| 실제 협상 참여 (`Proposal`/`Rejection`/`Ack`) | PASS | `negotiation_proposal=4`, `negotiation_rejection=1`, `negotiation_ack=1` (`participant 1 updating=True, itinerary_version=1`) |
| `NegotiationConclusion` 관측 및 해결 | PASS | `1건` (`conflict_version=0`, `resolved=True`, `table=[{1:2}, {0:1}]`) |
| 협상 후 우회 itinerary 반영 | PASS | `robot2`가 `plan=1004, ver=1`으로 북측 우회(`[-4, 0] → [-4, 3] → [4, 3] → [4, 0]`) 재계획 및 `Executing go_to_place [east_wait]` 재실행 |

## 3. 확인된 토픽 · 메시지 타입 · QoS (`get_publishers_info_by_topic` 실측)

| 토픽 | 메시지 타입 | Publisher 노드 | Reliability | Durability |
|---|---|---|---|---|
| `/rmf_traffic/negotiation_notice` | `rmf_traffic_msgs/msg/NegotiationNotice` | `rmf_traffic_schedule_node_*`, `negotiation_repro_adapter` | `RELIABLE (1)` | `VOLATILE (2)` |
| `/rmf_traffic/negotiation_proposal` | `rmf_traffic_msgs/msg/NegotiationProposal` | `negotiation_repro_adapter` | `RELIABLE (1)` | `VOLATILE (2)` |
| `/rmf_traffic/negotiation_conclusion` | `rmf_traffic_msgs/msg/NegotiationConclusion` | `rmf_traffic_schedule_node_*` | `RELIABLE (1)` | `VOLATILE (2)` |
| `/rmf_traffic/negotiation_states` | `rmf_traffic_msgs/msg/NegotiationStates` | `rmf_traffic_schedule_node_*` | `RELIABLE (1)` | `TRANSIENT_LOCAL (1)` |
| `/rmf_traffic/negotiation_statuses` | `rmf_traffic_msgs/msg/NegotiationStatuses` | `rmf_traffic_schedule_node_*` | `RELIABLE (1)` | `TRANSIENT_LOCAL (1)` |
| `/rmf_traffic/itinerary_set` | `rmf_traffic_msgs/msg/ItinerarySet` | `negotiation_repro_adapter` | `RELIABLE (1)` | `TRANSIENT_LOCAL (1)` |

> 참고: `rmf_traffic_msgs/msg/NegotiationStatuses`의 시퀀스 필드명은 `negotiation_statuses`가 아니라 `negotiations` (`NegotiationStatus[] negotiations`)임을 확인했습니다.

## 4. 협상 흐름 요약 (`schedule.log` 및 `repro_evidence.json`)

1. `robot2`가 `compose`(`go_to_place` → `east_wait`) 요청을 받아 `plan=0, ver=0`을 등록.
2. `robot1`이 `unstable_get_participant().set_itinerary()`로 동일 시간대 역방향 경로(`plan=0, ver=0`)를 등록.
3. `rmf_traffic_schedule`가 `Require negotiation for: 0 1`을 감지하고 `NegotiationNotice(conflict_version=0, participants=[0, 1])` 발행.
4. `robot1`은 유휴 상태이므로 `RobotContext::respond()` 내 `StubbornNegotiator`로 응답하고, `robot2`는 활성 `GoToPlace::Active::_respond()`(`services::Negotiate::path()`)로 우회 경로(`plan_id=1004`)를 제안.
5. `Resolved negotiation [0]: 1:2 0:1`로 `NegotiationConclusion(resolved=True)` 및 `NegotiationAck`가 완료되고, `robot2`의 `itinerary_set`이 우회 경로(`ver=1`)로 갱신됨.

## 5. 협동3 Fleet Adapter 통합과의 구분

- 본 실험은 **RMF Traffic Schedule의 사후 충돌 감지 및 협상 프로토콜이 Jazzy 2.7.2에서 정상 동작함**을 독립 증명한 것입니다.
- 협동3 Fleet Adapter에서 순차 요청 시 `NegotiationNotice`가 0건이었던 이유는 `GoToPlace`의 초기 `FindPath`가 `ScheduleRouteValidator`로 사전 회피 및 `dependencies`(`WaitForTraffic`)를 생성하기 때문이며, 실제 차량/Nav2 추종·지연·장비 인터락 통합 문제는 별도 계층에서 검증해야 합니다.
