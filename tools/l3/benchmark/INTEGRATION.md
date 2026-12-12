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

## 2차 통합 계약

| 발행 위치 | 이벤트와 상관 ID | 완료 조건 |
| --- | --- | --- |
| 협동3 `control_node.py`의 `on_summon`, 작업 접수·취소 콜백 | `request`, `assigned`, `cancel_requested`, `request_accepted`. 논리 task_id와 request_id 보존 | 서비스 수락과 배정을 각각 타임스탬프 |
| 협동3 `scenario_fsm.py`의 worker 및 `SummonRunner._run` | `start`, `terminal`, `duplicate_request`, `request_recovered`, `request_uncertain` | 하나의 논리 요청당 권위 있는 terminal 하나. late_result는 별도 이벤트 |
| 협동3 `rmf_backend.py`의 `RmfIo.send`, 상태 수신과 `RmfBackend` 이동 경로 | 요청 ID → RMF booking → activity → MoveTo UUID 결합, 취소와 정지 구분 | 연결 근거와 상태 출처를 저장 |
| repair_rmf `adapter.py`의 goal callbacks, pose freshness 및 `set_available` | `action_start`, `action_terminal`, `fault_detected`, `recovered`, booking/activity/goal 및 fault_id | stale, action unavailable 및 실제 정지의 개별 확인 |
| 협동3 `reservations.py`의 예약·잠금 전이, L2 협상 계측 | `zone_lock`, `zone_unlock`, `lane_closure`, `negotiation`, `yield`, `wait_start` | holder, lane index, graph ID, 원인 이벤트, wait interval. WAITING을 YIELDING으로 변환하지 않음 |

모든 producer는 run/scenario/condition, clock_type, clock_epoch, seconds를 기록한다. 로컬 도달 관측과 프로세스 시간은 monotonic, Isaac /clock은 ros_sim이다. 역행 시 epoch 증가, pause에서는 timestamp가 유지된다. source stamp·수신 시각·실제 정지 확인은 각각 보존한다. L3의 wall UNIX timestamp는 `clock_type:wall`로 가져올 수 있다. 동일 task의 request_id와 booking은 명시적 응답 연결을 통해 결합하며, fixture 장비 완료와 이동 실행 표본의 증거 유형을 보존한다.

참조한 원격 추적 브랜치의 공개 계약 및 보고 자료는 L1 `f92cda7`, L2 `26014c0`, L3 `3cada25`, 시각화 `85d8dca`다. L1의 직접 RMF 취소, L2의 독립 다중 로봇과 폐쇄 차선, L3의 Core 배정/Compose는 각 도구의 조건에서 관측했다. 공통 관제 API, 동일 graph/config, 복합 작업 종결, 재시도/중복 동작과 실제 정지는 통합 SHA에서 다시 계측한다.

Isaac 승인 환경에서 12월 13–16일의 이전 수집 일정에 다음 옵션을 추가한다. `--clock`은 ros_sim reset epoch를 계산한다. namespaced AMCL, TF, odom, MoveTo Action 상태는 monotonic 수신 시각과 원본 header stamp를 함께 보존한다. Frame 합성, 실제 정지, booking↔UUID 연결은 검증된 통합 이벤트나 후처리에서 수행한다.

```bash
python3 tools/l3/benchmark/collect.py --metadata "$RUN_DIR/isaac.metadata.json" \
  --out "$RUN_DIR/events.jsonl" --topic /benchmark/events --robot robot1 \
  --clock --odom-topic odom --seconds 180
```

collector는 관제 상태 전이와 RMF relay의 booking 상태도 관측 이벤트로 저장한다. 관제의 표시 OFFLINE은 fault_id가 연결되기 전까지 복구 지표에 사용하지 않는다. 두 대 실험에서는 `--robot robot2`를 추가한다. 실제 odom topic이 다르면 `--odom-topic`에 로봇 상대 이름을 전달한다. 최종 승인 조건에서 수집하는 경우 메타데이터의 `measurement_stage`를 `final`로 설정한다.
