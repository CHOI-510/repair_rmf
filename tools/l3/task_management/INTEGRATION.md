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

## 2차 CPU 검증에서 드러난 통합 요구사항

- Jazzy Direct API는 종료된 booking의 동일 request ID를 다시 받아 task를 두 번
  시작했다. `control_node.py::on_work_request`에서 업무 요청 키와 최초 booking의
  매핑을 영속화하고 전송 전에 함께 기록한다. 이미 등록된 키는 기존 booking 상태를
  반환하며, 동일 키에 다른 payload가 들어오면 거절한다. 응답 timeout 후에는
  booking 및 소유권을 먼저 조회한다. 동시·재시작·장애 복구 테스트로 재발을 확인한다.
- `adapter.py::stop_motion`과 MoveTo 결과 콜백에서 소유권 세대, execution
  identifier와 goal UUID를 대조한다. 정지 확인 전에 다음 실행을 발행하지 않고,
  뒤늦은 이전 완료는 pose 갱신, 예약 해제 및 RMF 완료에서 제외한다.
- 이동 실패·pose stale 확인 후 commission을 끄고, 기존 백엔드의 실제 pose와
  Nav2 정지가 확인될 때 재등록한다. Fake에서 명시적인 offline 전환까지 검증했으므로
  운영 adapter의 실제 pose freshness·복귀 조건과 동적 ROS 연결 상실을 별도로 검증한다.
- 장비 timeout에서는 booking 취소와 별도로 장비 완료·정지 확인을 기다린다.
  장비 상태가 불명확한 동안 예약과 격리를 유지한다. UI/DB에는 Core `canceled`와
  실제 원인(이동 실패 또는 장비 timeout)을 같이 기록한다.
- 후보별 원래 점수는 현재 관측한 Core 로그에 없다. 동일한 요청을 로봇 하나씩
  commission했을 때의 fleet 입찰 값을 기록했다. 같은 경매의 후보별 비용이 필요하면
  TaskPlanner 평가 지점의 구조화 출력이나 현재 버전의 별도 진단 인터페이스가 필요하다.

## 3차 적용 계약 · 영속 요청 키와 복구

원장 구현 적용 SHA는 `17aca59da152ddbf2e7bb8abc6e08dba0e13c8a4`다.

- 진입점은 협동3 `control_node.py::on_work_request`다. RMF 모드에서 업무 키와
  기존 관제 작업 행, 재고 차감 및 예약 의도를 관제 DB의 트랜잭션으로 묶는다.
  그 뒤 원장의 단일 제출 claim을 획득한 실행자만 외부 요청을 전송한다.
  독립 SQLite는 검증용으로, 운영에서 DB를 분리하면 트랜잭션 경계와 재시작 복구를
  별도 검증해야 한다. 운영 저장소는 하나의 업무 키에 하나의 원본 행을 보장한다.
- FSM 모드는 기존 Allocator 및 `ScenarioRunner`가 소유한다. RMF 모드의 자동
  배정은 Dispatcher가 소유하고, Direct는 명시된 fleet·robot으로만 전달한다.
  접수 후 backend와 배포 scope를 고정한다. 불확실·실행 중에는 다른 backend로
  넘기거나 새 키로 암묵적으로 재시도하지 않는다.
- API는 application ID, payload hash, 요청 종류와 최초 제출 시각을 저장한다.
  전송은 원장이 발급한 wire UUID로 상관화한다. RMF booking ID는 관측된
  실제 ID를 바인딩한다. phase/event ID와 MoveTo goal UUID는 별도 실행 단위다.
  애플리케이션 오류, Core 상태, 예약 해제 조건을 별도로 유지한다.
- `new`는 미전송이며 안전하게 claim할 수 있다. `submitting`은 내구성 claim을
  기록한 뒤의 모호한 구간이며 재시작 후 `uncertain`으로 취급한다.
  유효한 수락 또는 확실한 라벨 관측 뒤 `accepted`, underway 관측 뒤
  `executing`, 취소·실패·완료·확정 거절 뒤 `terminal`로 보존한다.
  종결 상태나 booking 대응을 늦은 상태가 덮어쓰지 못한다.
- A/B에서는 최초 제출이 가능하다. C/D의 claim 이후에는 같은 payload를 재발행하지
  않는다. 신뢰된 relay에서 동일 라벨의 예약이 하나로 확인되는 경우에만 읽기 전용
  복구를 시도한다. Direct는 wire UUID와 요청한 fleet·robot도 함께 확인한다.
  E/F/G에서 booking이 저장된 요청은 저장된 예약에 대한 상태 조회 또는 캐시 반환만
  수행한다. 증거가 없거나 모호하면 사람이 관제·RMF 기록을 대조할 때까지 보류한다.
- 설치된 `GetDispatchStates`의 조회 키는 생성된 task ID다. 응답에는 최초 ROS
  request ID가 없다. `task_discovery_request`는 지원 작업 탐색용이다.
  표준 상태 스키마의 booking labels와 배포별로 격리한 신뢰된 상태 relay를
  활용하며, relay 유실이나 전체 RMF 재시작이 예상되면 장기 작업 이력 저장을 추가한다.
  동일 scope에서 Dispatcher booking ID를 재사용하지 않도록 배포를 관리한다.
- 같은 키의 취소·실패 결과는 캐시하고, 업무 재실행은 명시적인 새 키로 받는다.
  Cancel API와 실제 정지·장비 예약 해제는 별도 확인이 필요하다.
  불확실한 작업은 다음 위험 동작 및 예약 해제를 계속 막는다.

통합 전 `python3 -m unittest discover -s tools/l3/task_management -v`와 README의
격리 Docker에서 `suite=recovery`, `suite=regression`, `suite=concurrent`를 실행한다.
파일시스템 전원 장애, DB 유실, 운영 장기 상태 이력과 다중 관제 인스턴스 전환은 별도 검증한다.
