# 통합 및 계측 계약

| 담당 | 요청 데이터 | 근거 위치와 확인 방법 |
| --- | --- | --- |
| L1 | 관제 요청 ID, 로봇 ID, 목표, 접수/실행/종결 및 하위 Action UUID, 취소·정지 단계의 연결 | 협동3 `repair_control/repair_control/scenario_fsm.py`, `move_backend.py`, `/control/status`, `/robotN/move_to/_action/status` |
| L2 | 고유 협상 ID, conflict 구간, 양보를 실행한 로봇 및 사유, 대기 start/end, lane closure, zone owner 및 잠금/해제 | RMF schedule 및 L2 도구, FSM reservations. 동일 frame 위치와 표본 구간·주기, footprint, graph 해시 |
| L3 | 요청·배정·실행 이벤트, 작업·activity·robot·goal UUID, Compose 자식과 부모, 늦은 결과, 재시도 및 중복 실행 | L3 task-management 도구 및 `/repair_rmf/task_states`의 booking. 작업의 논리 ID는 retry를 거쳐 유지 |
| 본체 | `request`, `assigned`, `start`, `terminal`, `cancel_requested`, `stop_confirmed`, `fault/fault_detected/recovered`의 clock/epoch와 상관관계 | 관제 worker와 이동 backend hook, RMF `repair_rmf/adapter.py` 및 상태 relay. 수락, Action terminal, 실제 로봇 정지 표본은 각각 유지 |

기존 연동에는 공통 배정·실행 계측 채널이 없다. S01은 업무 요청과 결과의 관측 시간을 사용한다. Fake 위치는 0.2 m 도달 검증에 사용하며 샘플 거리나 물리 안전 지표로 변환하지 않는다. `collect.py`는 정규화 ROS `std_msgs/msg/String` 이벤트 토픽에서 읽는다. 해당 토픽 발행 계측은 상위 통합 작업이다. 파생 데이터가 필요한 원본 topic은 rosbag으로 별도 보존한다.

| 날짜 | 검증 | 최소 자료 |
| --- | --- | --- |
| 12월 13일 | PoC 3 이동·취소 | goal UUID, TF·odom, 취소 요청/수락, task terminal, 정지 구간 |
| 12월 14일 | robot2와 L1 | robot1/2 매핑, 소환·복귀, 두 로봇의 clock과 frame |
| 12월 15일 | L2 교통과 구역 잠금 | 협상, 양보, lane/zone 이벤트, 동일 frame 동시 pose와 간격 |
| 12월 16일 | L3 배정 또는 Compose | 작업/활동 ID와 상태 전이, 후보 로봇 및 실제 배정 |

Isaac PC의 승인된 격리 세션에서 환경·브랜치·SHA·graph/map·fleet·로봇 설정을 저장한다. `examples/isaac.metadata.json`의 모든 null을 채운 뒤 실행별 외부 저장소를 사용한다.

```bash
python3 tools/l3/benchmark/collect.py --metadata "$RUN_DIR/isaac.metadata.json" \
  --out "$RUN_DIR/events.jsonl" --topic /benchmark/events --seconds 180
ros2 bag record -o "$RUN_DIR/passive-bag" /clock /control/status /repair_rmf/task_states \
  /robot1/tf /robot1/tf_static /robot1/odom /robot1/move_to/_action/status
python3 tools/l3/benchmark/benchmark.py "$RUN_DIR/events.jsonl" --out "$RUN_DIR/report"
```

토픽은 `ros2 topic list -t`로 확인하고 실제 filtered odom, Nav2 Action status 및 robot2 토픽을 필요에 따라 추가한다. 시간 reset 직후 epoch를 증가시킨다. 별도 wall monotonic 및 ROS sim 이벤트를 구분한다. 도착 판정, pelvis/base frame, 정지 임계값 및 관찰 지속 시간을 사전에 고정하고 기록한다. collector에서 잘못된 JSON은 ROS 진단으로 남기므로 stderr를 함께 보존한다.
