# 협동3 연결

Fleet은 하나로 유지하고 로봇별로 콜백 큐, ActionClient, freshness와 motion 상태를 소유한다. `adapter.py`는 repair_rmf `564c440`의 FakeFleet 동작을 import하며 협동3 MoveTo와 Fake 서버를 그대로 사용한다. 본체에 반영할 때는 로봇 상태 기계와 Fleet 수명주기를 분리해 실험 코드의 상속 초기화 우회를 제거한다.

관제에는 로봇·작업·Activity·Action UUID와 함께 대기 원인 및 근거 이벤트 ID를 전달한다. 협상에 따른 대기 증거가 확보될 때만 `YIELDING=9`를 발행한다. 작업 대기, 장비 잠금, stale, offline, 비상정지는 별도 원인으로 유지한다.

PR #19의 목적지 예약과 경로 구역 권한은 실제 정지와 종결 확인까지 유지한다. PR #28의 기본 FSM 및 RMF 요청 전 예약 조건을 보존한다. lane close/open은 계획 입력으로 취급한다. 자원 승인에는 별도로 fresh pose, footprint, 진행 중 경로 권한, 기존 장비 holder 및 실제 정지가 필요하다. 구역 잠금이 중첩되면 마지막 holder가 해제될 때만 lane을 연다.

## 3차 계약 · RMF 계획 대기와 실행

- 본체 `repair_rmf/adapter.py`의 Fleet 생성과 로봇 등록을 분리한다. `tick`, `navigate`, Action 완료·취소 콜백은 로봇별 pose freshness, task ID, opaque EFC Activity 식별자, goal UUID 및 현재 plan ID에 귀속시킨다. 새 plan과 Stop에서 이전 명령을 폐기하고, 이전 Action의 terminal 및 실제 정지를 확인한 뒤 다음 명령을 허용한다.
- EFC 목적지 콜백은 목적지와 완료 핸들을 제공한다. 본체는 실제 Nav2 경로 및 시간 추정이 RMF itinerary와 맞도록 검증해야 한다. 실험의 `trajectory_segment`와 timed Fake는 관측용이다. 영상·실측과 대조하기 전에는 절대 시각 보간이나 비안정 participant 바인딩을 본체에 옮기지 않는다.
- 관제 이벤트에 robot ID, participant ID, task ID, Activity 식별 토큰, Action UUID, plan ID, 이벤트 발생 시각, 시작·종료 종류, 원인과 근거를 포함한다. EFC의 실제 traffic dependency 대기 시작과 해제를 쌍으로 연결하고 같은 작업의 후속 진행을 확인한다. 통합 시 호환되는 버전에서 구조화한 콜백으로 연결하며 이 PoC의 로그 문자열은 검증용이다. fixture의 `RMF_PLANNED_WAIT`는 회전 및 시각 예약을 포함할 수 있으므로 단독으로 YIELDING을 발행하지 않는다.
- 구역 lane close/open은 합의된 지도 버전의 방향별 lane 목록에 적용한다. 예약 보유·현재 구역 점유·pose stale·실제 정지 미확인은 장비 승인을 차단한다. 마지막 장비 holder가 구역을 비웠다는 확인 후 재개한다. 협동3 관제는 장비 승인과 예약권을 소유하고 RMF는 계획상 lane 사용을 관리한다. Action 취소 접수, Action terminal, fresh TF 및 odom 정지 안정 구간을 별도 확인한다.
- 통합 순서는 다중 로봇 상태 분리, 계획과 실행 경로 대조, 교통 대기 이벤트, 구역·차선 매핑, 장비 승인 연결이다. 회귀는 기존 disjoint·cancel·offline·close/open, 중복 이벤트, 예약 경쟁, 우회 불가, stale 상태에서 승인 차단, 물리 경로 이탈을 포함한다. 이미 검증한 기반 SHA는 `c1947fd`이며 3차 fixture 커밋의 검증 범위는 REPORT에 기록한다.

## 실제 정비소 검증 준비

기존 `check_map.py`로 설정 waypoint 18개를 정적 검사했다. 검증할 후보는 충전점에서 공용 통로 접근까지, 공용 통로에서 정비 대기점까지, 대기점에서 트레이·보관소까지다. 기존 locations 설정과 Isaac TF로 각 접근점·대기점을 대조하고, 실제 주행 로그에서 구간을 확정한다. 확정한 방향별 lane과 footprint 확장 구역을 교차 검사해 `lane_lift_1`, `lane_lift_2`의 lane 인덱스 후보를 산출한다. 형상 없는 구역은 매핑에서 보류한다.

Isaac 검증에서는 시계와 map 기준을 먼저 확인하고 두 로봇을 서로 다른 안전한 대기점에 둔다. TF/odom과 Nav2 경로, RMF 계획·dependency 이벤트를 같은 시계로 수집한다. 한 번에 한 구간을 실행해 경로 정합과 정지 위치를 확인한 뒤, 종료점이 분리된 동일 교차로 시나리오를 반복한다. 겹치는 정지 영역 또는 계획 밖 경로가 발견되면 다중 시험을 중단하고 그래프와 실행 조건을 재검토한다.

## 최종 독립 검증에서 확인한 수정과 책임 경계

- `adapter.py`의 `on_itinerary`는 participant별 Set/Delay/Clear를 version 순서로 materialize한다. Delay는 절대 시간이 아닌 나노초 증분이다. 중복 버전은 무시하고 누락 버전이나 Clear는 재생을 무효화한다. RMF의 새 전체 itinerary와 현재 plan ID가 확인되면 새 명령을 검토한다. 나노초 이동 근거는 [RMF Traffic 3.3.3 Participant 구현](https://github.com/open-rmf/rmf_traffic/blob/3.3.3/rmf_traffic/src/rmf_traffic/schedule/Participant.cpp)에 있다.
- active MoveTo 중 같은 plan의 Delay는 EFC 자신의 ETA 피드백과 섞여 있다. 매 Delay로 이동을 다시 멈춘 첫 시도는 피드백이 누적되어 두 번 timeout을 유발했다. 최종 fixture는 실제 출발 전 지연을 반영하고, 출발 뒤에는 최신 지연을 기록하면서 원래 실행 구간의 속도를 유지한다. 새 plan ID 또는 무효화 수신 시 구 계획을 정지·중단한다. 본체에서는 명령 수명과 Schedule 변화의 출처를 분리하고 Nav2의 새 경로 및 ETA로 재계획하도록 연결한다. 실험 보간기를 본체에 이식하지 않는다.
- 기존 병목의 charger 출구는 각각 west_wait와 east_wait 하나다. 서로의 목표가 상대의 필수 출구다. 북쪽 두 waypoint는 별도 대기 후보지만 연결 lane이 우회로에도 쓰이고 목표점의 지속 점유를 해소하지 못한다. 출구를 비우는 임무 및 검증된 대기·정지 영역이 확보될 때까지 실험에서는 상대 pose·footprint, stale 및 진행 중 명령을 확인해 미확인 진입을 보류하고 제한 시간 뒤 취소한다. 이 정책은 fixture safety gate이며 RMF 협상이나 장비 Reservation으로 분류하지 않는다.
- 실제 사후 협상은 `NegotiationNotice`와 같은 `conflict_version`의 `NegotiationConclusion`으로 관측한다. `resolved=false`는 실패/종결이며 승인과 양보의 근거가 아니다. 출구 분리 교차로의 dependency 대기·해제는 별도 이벤트다. 두 경로 모두 실제 제어와 pose를 대조한 뒤 관제 이벤트 계약을 적용한다. 협동3의 장비 승인, 예약 및 정지 확인 책임은 3차 계약을 따른다.

## 종료 시 통합 판정

검증 기준은 `1370603`이다. 출구 분리 교차로의 native dependency 대기·재개, clearance 정책의 병목 진입 보류, Lane Closure 및 cancel/offline 회귀는 PASS다. 협상 우회 적용 및 Fake 주행은 PARTIAL이며 정지한 상대의 가상 itinerary를 사용했다. 두 로봇의 협상에 의한 양방향 병목 정상 통과는 미입증이다.

관제에 전달할 때는 Conclusion과 동일 conflict version의 ACK 및 participant별 itinerary version을 연결한다. `resolved=false`와 양쪽 `updating=false`는 해당 협상이 경로를 갱신하지 않았다는 증거다. `resolved=true`와 활성 participant의 `updating=true`는 승인된 계획 변경의 근거이며 Action terminal과 실제 이동 완료는 별도로 검증한다. 보호 정책의 진입 보류에는 독립 clearance 원인을 기록한다. 기존 예약, 장비 승인, 정지 확인 및 YIELDING 계약을 유지한다.
