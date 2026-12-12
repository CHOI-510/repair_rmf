# 협동3 관리자 GUI 통합 계약

## 12월 18일 시연 방식

| 방안 | 사용 범위 | 필요 조건 |
|---|---|---|
| 공식 RMF Web 별도 실행 | Office 시연에서 지도, fleet, task, Schedule 표시 | 고정 Jazzy 이미지, building map publisher, 동일 DDS 및 clock, 별도 제어 접근 제한 |
| 관리자 GUI와 보조 창 | **이번 시연 권장**. 작업자 UI를 유지하고 같은 PC에서 관측 화면을 별도 탭으로 연다 | Fixture/Replay 또는 도메인 155의 준비된 입력 |
| 읽기 전용 API | 상태 일부를 GUI에서 사용할 때 GET snapshot을 소비 | 이후 동일 origin 프록시 또는 GUI 자체 backend 경유 |
| 기존 화면에 선택적인 배지 추가 | backend·소스 나이·UNKNOWN만 상단에 표시 | Claude가 후속 변경하고 현장 UI에서 회귀 확인 |

읽기 전용으로 확인한 기존 웹 진입점은 `repair_web/web/index.html`, 상태 및 제어 연결은 `repair_web/web/app.js`의 `main()`, `connect()`, `render()`, `call()`이다. `connect()`는 rosbridge를 통해 `/control/status`의 `repair_interfaces/msg/SystemStatus`를 구독한다. Qt 작업자 화면은 `repair_gui/repair_gui/worker_gui.py`의 상태 구독 및 `_on_status`를 사용한다. 기존 GUI는 장비/작업자 제어와 안전 표시를 담당한다. 이 보조 화면은 telemetry의 출처 및 나이를 표시하고 과거 사건을 재생한다.

시연에는 localhost 8155를 사용한다. 기존 rosbridge의 9090 및 공식 Alpha Dashboard 3000, API 18080, trajectory 8006과 별도다. 임베딩 대신 별도 탭을 열면 CORS, 프레임 정책, 기존 rosbridge 설정 변경이 필요 없다. 관측 탭은 자체 HTTP GET만 사용한다. 원격 브라우저, 공유 ROS 도메인 136 및 팀 네트워크 연결은 이 구성을 벗어난다.

## 상태 데이터 계약

| 입력 | 처리 |
|---|---|
| `/<robot>/amcl_pose` (`PoseWithCovarianceStamped`) | Fake 관측 pose. frame=map, 증가하는 wall stamp, 3초 안의 stamp를 수용. |
| `/<robot>/tf`, `/<robot>/tf_static`, `/clock`, 초기 `amcl_pose` | Isaac 전용. 기존 `repair_rmf.tf_pose.attach()`의 측위 gate와 sim clock/TF freshness 재사용. |
| `/fleet_states` (`rmf_fleet_msgs/msg/FleetState`) | fleet 이름으로 필터링. `RobotState.mode`와 보고된 `path`를 표시. WAITING/PAUSED는 그대로 유지. |
| `/lane_states` (`rmf_fleet_msgs/msg/LaneStates`) | fleet 이름에 해당하는 최근 `closed_lanes` snapshot. transient local. 같은 graph와 lane index 필요. |
| `/repair_rmf/task_states` (`std_msgs/msg/String`) | 기존 `repair_rmf/task_state_relay.py`의 transient-local JSON. RMF booking ID와 assigned_to 및 active phase/events 사용. adapter의 server_uri는 relay 주소 또는 공식 API 주소 중 실제 선택을 기록한다. |
| RMF Schedule WS | `--trajectory-port`의 loopback 서버에 trajectory 질의. fleet/robot 이름이 일치하는 60초 창의 knot만 표시. WS conflicts는 YIELDING으로 변환하지 않는다. |
| Codex 3 `EVENT_SCHEMA.md` 리포트 | `events[].timestamp/request_id/task_id/rmf_state`. 동일 보고서의 계약에 따라 연결. |
| Codex 4 `metrics.json` | `runs[].metadata/metrics`를 읽고 수치 계산을 원본에 위임. |
| Codex 2 또는 별도 수집기 JSONL | 아래 정규화 계약으로 녹화한 뒤 Replay. 실시간 producer 배선은 미검증. |

`GET /api/config`는 mode, provenance, backend, fleet, graph, map 메타데이터다. `GET /api/state`는 robots, task, traffic, zone, lanes, equipment, level, events와 cursor를 반환한다. `GET /api/benchmark`는 입력 보고서 또는 JSON null이다. `cursor`와 각 event의 `at`의 차이가 나이(초)다. Live의 clock은 관측 프로세스 monotonic이고 Replay는 해당 녹화의 clock이다. Timestamp는 다른 서버의 절대 시각과 직접 비교할 수 없다. API의 연결 상태, pose 가용성, 개별 이벤트의 근거는 각자 별도 필드다.

### 정규화 Replay

파일은 같은 clock과 좌표계의 줄 단위 JSON이다. `id`는 실행 내 이벤트 식별자로 재전송 시 보존한다. `key`는 동일 상태를 갱신하는 대상이다. `source`로 근거를 표시한다. 예시는 합성 데이터다.

```jsonl
{"at":1,"id":"r:1","type":"pose","key":"robot1","x":-15.5,"y":-7.7,"yaw":0,"level":"L1","source":"fixture"}
{"at":2,"id":"r:2","type":"plan","key":"robot1","points":[[-15.5,-7.7,"L1"],[-12.5,-7.7,"L1"]],"goal":"test_goal","source":"fixture"}
{"at":3,"id":"r:3","type":"traffic","key":"neg-1","status":"YIELDING","detail":"협상 결정의 participant 및 지연 라벨","source":"fixture"}
{"at":4,"id":"r:4","type":"zone","key":"lift_1","status":"LOCKED","holder":"equipment-A","source":"fixture"}
```

추가 `type`은 `robot`(이동 상태), `schedule`(level을 포함하는 points 배열들의 segments), `task`(request_id, rmf_id, robot, category, phase, activity, details), `lanes`(fleet 이름 key, closed 정수 배열), `equipment`, `level`이다. fixture의 zone polygon은 `[[x,y], ...]`를 쓰며 level이 있으면 해당 지도에서만 표시한다. 한 대상의 오래된 `at`은 최신 상태를 덮어쓰지 않는다. 최근 4096개 이벤트 ID 범위에서 중복을 방지한다.

## Claude 통합 확인 사항

1. 시연에서는 `repair_web/web/index.html`에 링크를 추가해야 할 때에만 `127.0.0.1:8155`를 새 탭으로 연다. 같은 PC의 근무자 화면을 그대로 쓸 때는 두 탭을 미리 열어두는 것으로 충분하다.
2. `repair_rmf/adapter.py`의 `server_uri`와 기존 `repair_rmf/task_state_relay.py` 사용 여부를 명시한다. 공식 API와 relay를 동시에 쓰려면 별도 검증된 fan-out 또는 상태 조회 경로가 필요하다. booking ID ↔ 관제 request ID 및 robot 단위 workload를 제공할 때 권한·epoch와 함께 상관관계를 기록한다.
3. Codex 2 관측의 협상 결과 및 양보 원인, 구역 holder/예약, closure fleet/graph ID, 장애/복구 식별자를 계약에 매핑한다. fleet WAITING과 YIELDING, closure와 물리 정지, 작업 취소 수락과 종료·정지 증거는 서로 다른 관측이다.
4. 지도 원점, level, adapter 좌표 변환, waypoint/lane index를 사용 그래프와 대조한다. 다층 lane index가 실제 adapter의 생성 인덱스와 일치하는지 별도로 확인한다. Nav2 지도와 RMF 지도 간 변환이 있으면 producer에서 변환 후 제공한다.
5. `repair_interfaces`와 기본 FSM 동작을 유지한다. 보조 창의 과거 표시나 연결 상태를 안전 판단과 장비 제어에 사용하지 않는다.

## 2차 실제 입력 계약

| 입력 | 처리 |
|---|---|
| `/rmf_traffic/participants` (`rmf_traffic_msgs/msg/Participants`) | 최근 Schedule 등록 스냅샷. participant owner/name을 선택 fleet/robot과 대조한다. 등록과 pose freshness는 독립이다. |
| `/rmf_traffic/negotiation_notice`, `/rmf_traffic/negotiation_conclusion` | 충돌 버전 및 participant의 실제 메시지. 결론은 RESOLVED 또는 ABANDONED다. 검증된 명시적 양보 이벤트만 YIELDING으로 표시한다. |
| `/control/status` (`SystemStatus`) | ROS stamp가 진행하는 스냅샷의 로봇, 작업, 장소, 장비, ESTOP. 위치는 AMCL/TF로 확인한다. OCCUPIED_REPORTED는 관제에 보고된 점유·예약·장비 holder 상태이며 전용 구역 잠금 근거는 별도로 받는다. 관제 YIELDING enum은 YIELDING_REPORTED다. |
| `/l3_task_state_updates` 또는 기존 relay | `{type:"task_state_update",data:{...}}` 또는 data 객체. RMF booking/assignment 및 active/완료 phase와 활동 상태를 표시한다. |
| `--events-topic` | Codex 4 v1 `run_id/event_type/timestamp/clock_type/clock_epoch/event_id/robot_id/task_id` 또는 정규화 JSON. 시계·epoch와 근거를 보존하고 같은 producer·대상의 지연 상태를 무시한다. topic 이름은 producer에 맞춰 지정한다. |
| 공식 Schedule WS | Jazzy의 실제 60초 trajectory query 검증. 선택 fleet/robot의 spline knot를 표시하고 연결 실패 시 재시도한다. 수신 공백의 계획 표시는 만료된다. |

L1은 request/start/arrival/cancel_requested/stop_confirmed/TF stale/clock pause 또는 reset/offline/recovered를 별도 이벤트로 전달한다. L2는 충돌 버전, lane update, zone holder/lock, reroute를 해당 producer에서 명시한다. L3는 duplicate/state_confusion/recovery 근거를 producer가 제공한다. 일반 대기·장비 대기·장애 정지는 각각 전달한다. 뒤늦은 non-terminal 작업은 terminal을 덮어쓸 수 없다. 재개를 확인한 Replay에서만 `confirmed_reopen`을 사용한다.

### Claude 적용 순서

1. 관제의 `repair_control/repair_control/status_monitor.py`에서 `StatusMonitor._tick()`의 기존 계약을 사용한다. `_locations()`의 합성된 위치 점유와 장비 잠금을 분리해 전달한다. 시연 backend 설정은 `control_node.py`에서 선택한 값과 맞춘다.
2. `repair_rmf/adapter.py`의 `server_uri` 및 `task_state_relay.py`를 확인한다. 관제 요청과 RMF booking ID의 대응 관계가 필요하면 backend 또는 relay에서 명시한다.
3. 독립 155/LOCALHOST 셸에서 `ros2 topic info /control/status --verbose`, `ros2 topic info /repair_rmf/task_states --verbose`, `ros2 topic info /rmf_traffic/participants --verbose`로 producer를 확인한다. 보조 화면은 localhost 8155에서 열고 `curl -fsS http://localhost:8155/api/state`와 화면의 source/age를 대조한다.
4. 기존 관리자 GUI는 업무·장비 제어 창으로 유지한다. 시연 화면은 별도 탭으로 연결한다. 공식 관람용 세션에는 제어 권한을 부여하지 않는다.

통합할 구현 커밋은 `f0cfc7512c6af85459af05f5d2be304b06877e42`다.
