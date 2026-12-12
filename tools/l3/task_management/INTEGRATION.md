# 협동3 통합 계약

- `repair_rmf/adapter.py`의 `FakeFleet` 초기화에서 검증된 Compose category만 허용하고
  `EFC.RobotCallbacks`의 unsupported callback을 장비 executor로 연결한다.
  `set_available`의 dispatch commission은 FSM에서 명령 소유권을 넘기고
  pose·MoveTo 상태 검사를 통과한 로봇에만 활성화한다.
  `tick`, `navigate`, `on_result`, `stop_motion`의 기존 pose 및 goal 확인을 유지한다.
- 협동3의 기존 작업 진입점에서 작업마다 backend를 고정한다. 기본값은 `fsm`이다.
  RMF 모드에서 fleet/robot 지정이 없는 작업은 Dispatcher가 배정한다.
  이동은 RMF adapter가 협동3 MoveTo로 발행하고 기존 장비 예약과 인터락을 통과한다.
  같은 로봇에 FSM 이동과 RMF 이동을 동시에 허용하지 않는다.
- 요청 ID, booking ID, RMF phase/event ID, MoveTo goal UUID 및 기존 장비 작업 ID를
  각각 기록한다. 소유권 세대를 함께 저장해서 이전 이동과 장비 응답을 폐기한다.
  같은 booking/activity/세대의 재전송은 기존 처리 결과를 반환한다.
- 장비 실행 전에 예약 소유자, 작업 위치와 최신 pose, 장비 상태를 확인한다.
  성공은 기존 장비 완료 응답과 세대가 일치할 때만 보고한다.
  실패나 timeout 시 후속 활동을 격리하고 장비 상태를 확인한다.
  취소 응답과 정지 확인을 분리하고 미확인 중에는 예약을 유지한다.
- 어댑터의 `FleetUpdateHandle.set_update_listener`로 상태를 수집한다.
  UI에 queued, underway, completed, canceled, failed 등 실제 RMF 상태와
  별도 확인 대기 상태를 표시한다. 완료 기록 후 뒤늦은 비종결 상태로 되돌리지 않는다.
- 통합 순서는 상태 관측, RMF 명령 소유권 전환, 이동 단독 검증, 장비 dry-run, 실제 검증이다.
  FSM 기본값, 중복 요청, 지연된 결과, 예약 충돌, 장비 timeout, 취소 후 정지,
  장애 중 후속 명령 차단을 회귀 검증한다.

협동3 `repair_control/repair_control/control_node.py::on_work_request`에서
`allocator.pick`, `tasks.create`, `inventory.take_all`, `ScenarioRunner.start`의
기존 순서를 확인했다. RMF backend에서는 재고 트랜잭션과 작업 등록을 보존하고
배정 및 오케스트레이션을 booking으로 넘긴다. 거절이나 timeout 중 예약과 재고 보상의
소유자는 관제에 둔다. `on_task_cancel` 및 `on_equipment`가 기존 서비스 진입점이다.
`scenario_fsm.py::ScenarioRunner._exec/_do`의 E-stop 확인과 작업 단계 결과 기록을
통합 경로에도 적용한다. `reservations.py::try_acquire/start_transit/lock_zones` 및
`unlock_zones/release_all` 호출의 소유자 확인을 유지한다.
Fake 복합 경로는 정비소 경로와 별개의 3개 실험 waypoint를 사용한다.
