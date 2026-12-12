# Level 3 이벤트 JSON v1

`task_client.py`는 요청, RMF 응답, 관측된 최종 상태와 `events[]`를 출력한다.
`run_id`와 `scenario_id`는 실험 식별자, `request_id`는 ROS API 상관 ID,
`task_id`는 RMF booking ID다. 백엔드는 `rmf`, 환경은 `fake` 또는 `isaac`이다.
Fake 실행에서 `rmf_core`는 실제 Core 메시지의 관측을 나타낸다.
Dry-run 출력에는 관측 이벤트가 없다.

`timestamp`는 출력 프로세스가 관측한 UNIX wall clock 초이며 로봇 실행 시간은
`fleet.log`의 `fixture_*_start`와 `fixture_*_finish`에서 booking ID로 결합한다.
RMF 원문 `rmf_state`의 상태와 phase/event ID는 스키마 그대로 보존한다.
`fleet_id` 및 `robot_id`는 RMF `assigned_to.group/name`에서 읽는다.
ROS MoveTo goal UUID, 독립 활동 ID, 비공개 후보별 비용은 미측정이면 null이다.
`timeout`, `request_sent`, `request_acknowledged`는 클라이언트 관측 이벤트다.
취소 요청 응답과 `fixture_stop_confirmed`는 별개다.

## 영속 요청 확장

`--ledger` 실행에만 최상위 선택 필드 `ledger`가 추가된다.
`phase`, `booking_id`, `wire_request_id`, `final_status`, `error`를 담으며,
확인되지 않은 값은 null이다. 최상위 `request_id`와 기존 이벤트의
`request_id`는 application request ID다.
`wire_request_id`는 RMF 요청/응답 상관 ID이며 Direct booking과 같을 수 있다.
Dispatch booking은 Core가 별도로 발급한다.

`request_conflict`, `request_replay_cached`, `request_replay_blocked`,
`request_submission_uncertain`, `request_recovery_observe`,
`request_reconciled`, `request_reconciliation_unresolved`는
`evidence_type=request_ledger`이며 기존 v1 필드를 제공한다.
`ledger_phase`, `wire_request_id`는 이 이벤트들에 선택적으로 붙는다.
벤치마크의 실제 RMF 측정은 `evidence_type=rmf_core`로 선택한다.
캐시 응답에는 원래의 booking과 종결 상태가 반환되며 새 전송·실행 시각을 만들지 않는다.
강제 종료된 프로세스의 출력 JSON은 비어 있을 수 있으며 실험 matrix와 원본 로그에서 확인한다.
