# A02 · strict itinerary 실행 계약

## 현재 wire와 실행 권한

`/<robot>/l2_itinerary`는 `rmf_traffic_msgs/msg/ItinerarySet`이다. 로봇 이름은 네임스페이스에 있고 메시지는 Schedule의 숫자 participant ID를 담는다. `plan`은 itinerary 계획 ID다. `itinerary_version`은 Set 이후 Delay 등을 반영한 materialized 버전이다. 협상 Ack가 승인하는 값은 마지막 **Set** revision이므로 materialized 버전과 구별한다. 전체 route에는 map, 위치·yaw 및 ROS time 기준 나노초 waypoint가 있다. 정지 waypoint의 반복과 그 사이 시간은 대기다. 기존 MoveTo에는 목적지 x/y/yaw와 Action UUID가 있고 booking·revision 정보는 이 두 wire에 공통으로 존재하지 않는다. 토픽 수신, 목적지 일치 또는 subscriber 수만으로 backend가 실행권을 얻지 않는다.

## Nav2 연결용 명령 계약

`/<robot>/l2_command`는 reliable, volatile `std_msgs/msg/String`의 JSON v1이다. `authorize` 한 건은 로봇별 Adapter 세션, booking, 로봇, Action UUID, participant, plan, approved Set revision, materialized itinerary version, map, MoveTo 목표 및 해당 실행 구간을 함께 전달한다. `revoke`는 같은 세션·booking·로봇·UUID를 폐기한다. 최소 예시는 [wire fixture](../tools/l2/contracts/nav2-command-v1.json)다.

- Action UUID는 하이픈 없는 소문자 32자리 hex다. 명령과 Action은 서로 다른 채널로 전달되므로 어느 쪽이 먼저 도착해도 된다. backend는 해당 UUID의 명령을 제한 시간 동안 기다리고, 로봇·목표·세션·UUID가 일치하는 경우 한 번만 실행한다. 타임아웃·누락·불일치 시 모션 없이 실패를 보고한다. 동일 목적지로 새 UUID가 들어온 경우에도 앞 UUID의 명령을 재사용할 수 없다.
- `issued_ros_ns`와 `start_by_ros_ns`는 실행권 발급 및 Action 결합 만료 시각이다. v1 발급 창은 ROS 시간 1초다. backend는 만료 후 도착한 Action을 거부하고, 수신 후 로컬 monotonic 시간으로도 1초 이내에 결합한다. 결합 뒤 실제 출발은 waypoint 시간과 대기 계약을 따른다.
- `waypoints`는 이 Action의 순서 있는 실행 구간이다. 각 항목의 `ros_ns`는 공유 ROS 시계의 epoch 기준 ns이며 `pose`는 map의 `[x,y,yaw]`다. 첫 시각 전에 출발할 수 없다. 연속 좌표가 같아도 중간 대기를 지켜야 한다. 목표 중심점만 Nav2에 보내 전체 구간을 다시 계획하는 방식은 계약을 충족하지 않는다. 경유점·대기·통과 lane을 유지할 수 없으면 정지하고 Action을 ABORTED로 끝낸다.
- 실행 중 승인 변경은 새 UUID를 갖는 새 실행으로 처리한다. 기존 UUID의 revoke, 취소, Action terminal, terminal 이후 새 TF·odom 및 최소 200 ms 정지 확인이 순서대로 필요하다. 늦은 성공/취소 응답이 새 UUID의 상태를 바꿀 수 없다. revoke는 취소 요청과 함께 처리하며 액션이 늦게 도착해도 폐기된 UUID를 활성화할 수 없다. 취소 ACK만으로 terminal을 간주하지 않는다.
- 기존 `MoveTo` Action의 피드백 본문은 비어 있다. Adapter는 Action UUID 및 자신이 보유한 Action의 콜백을 기준으로 terminal을 처리하고, 위치·정지 판정은 TF/odom으로 수행한다.
- `l2_itinerary`는 Schedule 관측과 기존 TimedFake용이다. v1 backend는 `l2_command`에 첨부된 구간만 사용한다. Delay 메시지를 근거로 이미 활성화한 v1 구간을 임의로 바꿀 수 없다. 기존 구간의 경로 또는 대기 조건을 유지할 수 없으면 backend가 정지·ABORTED를 보고한다.
- Backend는 로컬 monotonic watchdog과 활동 중 ROS 시간 역행/정지 감지가 필요하다. 정지·이탈 판정과 속도 제한은 Nav2 backend가 맡는다. Adapter는 TF/odom freshness, Action timeout·실패 및 Schedule 변경을 검사한다. Adapter는 backend의 실제 경로 추종이나 물리 정지를 대신 증명하지 않는다. 경로 이탈 허용 오차는 실측 구성에서 정하며 예시 fixture는 계약 동작만 검증한다.
- TF/odom이 stale이면 Adapter는 새 실행을 막고 진행 중 Action을 취소한다. clock reset 또는 Schedule UUID/writer 변화 시 세션을 격리하고 이전 승인으로 재개하지 않는다. 종료 미확정 슬롯은 계속 보유한다. 실장비에서 backend가 통신을 잃어도 로컬 정지가 동작하는지 별도 검증이 필요하다.

## DB v8 신호의 범위

`rmf_execution_grants`의 row는 wire booking당 한 번 소비하는 최종 XY 실행권이다. 이 승인에는 RMF plan revision, segment, Action UUID 또는 재발급 세대가 없다. strict의 중간 경유점과 교체 Action에 v8 단일 grant를 그대로 사용할 수 없다. 최종 목표가 같아도 물리 재출발에는 새 실행권이 필요하다. 관제의 예약 권한은 기존 `ownership_db` 조회로 유지하고, v8 one-shot 실행권을 쓰는 모드는 별도로 제한한다.

## A01 최소 conformance fixture

같은 UUID라도 authorize→revoke→늦은 Action은 0회 실행이다. 첫 실행의 목표와 같은 좌표로 다른 UUID를 전송해도 대응하는 authorize가 오기 전에는 0회 실행이다. fixture 첫 경유 구간은 시작 전 대기가 있으며, 마지막 구간 전에도 같은 좌표에서 대기한다. 새 승인으로 재개하는 경우 기존 Action이 실제 terminal이고 새 정지 관측이 먼저 있어야 한다.

`strict_traffic:=true require_l2_command:=true l2_path_tolerance_m:=<검증한 m>`으로 v1을 선택한다. 기본 strict는 기존 TimedFake wire를 사용한다. v1에서는 command 토픽 구독 및 MoveTo 존재가 필요하며, Adapter는 실제 pose와 승인 polyline 사이의 XY 이탈을 넘으면 revoke·취소한다. 이 판단은 공간 검사다. 시간·정지 물리 검증은 backend가 담당한다.

CPU 실험에서는 domain 165, LOCALHOST, 전용 ROS_HOME에서 `PYTHONPATH=/rmf:/rmf/tools/l2:$PYTHONPATH`로 `python3 tools/l2/verify.py --sim-tf --command-v1 --scenario moving-replan --evidence /out/command-v1`를 실행한다. `tools/l2/contracts/command_fake.py`는 A01이 비교할 수 있는 synthetic 예시다.

### 정지 판정 및 DB v8 후보

Adapter는 Action의 최종 상태를 확인한 뒤 위치·yaw가 각각 0.025 m, 0.025 rad 이내에 머물고, pose stamp와 monotonic 수신 간격이 각각 200 ms 이상이고, TF 모드에서는 fresh odom이 0.02 m/s 및 0.05 rad/s 이하일 때만 교체를 허용한다. Action 응답을 잃거나 nonterminal 응답만 받으면 모션 슬롯을 격리한다. Schedule 재시작은 strict 세션의 명령 전체를 폐기한다.

A01 `d82af4f`의 zero-context 패치는 `9577cee`에서 적용 도구가 성공하더라도 Adapter 구문 오류를 만든다. 별도 `local/a02-nav2-v8-candidate` 브랜치로 관련 부분을 이식했다. `require_move_permit:=true`는 `ownership_db`와 direct 모드를 요구한다. 동시 direct는 A01의 분리 Fake AMCL 범위와 동일한 permit heartbeat를 사용한다. permit은 SQLite 트랜잭션에서 권한·로봇·목표·분리 범위를 확인하고 한 번 소비한다.

실제 A01 DB v8 스키마와 원장 API를 사용하는 strict fixture는 `--v8-ledger`를 추가한다. 이 시험은 기존 booking 예약을 읽는 strict 경로와 v8 one-shot 실행권 경로를 각각 검증한다. strict 경로에서 one-shot grant는 소비되지 않는다. 한 booking의 여러 경유점·교체 Action을 DB로 실행 승인하려면 A01에서 revision/segment 및 재발급을 표현하는 별도 grant 계약이 필요하다.

## B03 strict MoveTo 연동

B03 백엔드는 기존 UUID 결합과 함께 `schedule_id`, 증가하는 `command_sequence`와 동일 authorize의 주기적 갱신을 요구한다. 이 실행에서는 `ownership_db`가 필수다. v8 booking 소유권은 승인 전과 갱신 중에 검사한다. 예약과 direct 실행권의 DB 쓰기는 관제 및 기존 direct 경로가 소유한다. Strict 명령의 MoveTo yaw는 해당 Schedule 구간의 마지막 waypoint 방향이다. A04용 로봇 로그는 기존 이름으로 rosout에 올라가고 `ACTION_RESULT` 뒤에 UUID가 붙는다. 이전 단독 v1 fixture도 v8 원장을 사용하려면 `--v8-ledger`를 함께 지정한다.
