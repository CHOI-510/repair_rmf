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
