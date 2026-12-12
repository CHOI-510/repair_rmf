# 이벤트 계약 v1

JSON 배열, `{"events": [...]}`, JSONL 및 헤더가 있는 CSV를 읽는다. JSON 숫자와 CSV 숫자 문자열을 정규화한다. CSV 빈 셀은 미측정이다.

| 필드 | 규칙 |
| --- | --- |
| schema_version | 1 |
| run_id | backend 실행별 전역 고유 값, 재시도도 새 값 |
| scenario_id, config_id | 시나리오와 비교 조건 식별자, backend 공통 |
| source_sha | 두 소스 SHA를 같은 순서로 결합한 값 |
| backend | fsm 또는 rmf |
| environment | fake, isaac 또는 예시 환경명 |
| evidence_type | fixture, mock, fake_e2e, isaac, historical |
| robot_count | 설정된 로봇 수, 양의 정수 |
| event_type, timestamp, clock_type | 이벤트와 초 단위 시간, monotonic/wall/ros_sim |
| clock_epoch | 기본 0. 같은 시계의 reset 바로 뒤 증가 |
| event_id | 선택. 실행 내 고유하고 재전송 시 동일 |
| task_id | 논리 요청의 실행 내 고유 ID. 모든 작업 수명주기 및 상태 혼선 이벤트에 필요 |
| robot_id, activity_id, goal_uuid, backend_task_id | 실제 관측 시 기록 |
| status, failure_reason | terminal 상태는 success/failure/canceled/timeout, 세부 사유 별도 |
| fault_id, after_fault | 장애 이벤트 상관관계 ID, 장애 뒤 발행된 요청 표시 |
| path_distance, wait_duration, active_duration | robot_summary에 로봇별 실행 창 전체의 m 또는 s로 한 번씩 기록 |
| minimum_robot_distance | 동일 frame의 동시 관측에서 얻은 하한 표본값 m |
| covers | coverage 이벤트에서 관측 범위가 닫힌 카운트 이벤트 목록. CSV에서는 쉼표로 구분 |

작업 이벤트 `request`, `assigned`, `start`, `terminal`, `cancel_requested`, `stop_confirmed`를 별도 행으로 기록한다. ETL에서 수명주기 시간 열을 이벤트 행으로 펼친다. `request_accepted`와 취소 수락은 참고 이벤트다. 장애 순서는 `fault`, `fault_detected`, `recovered`. 교통 이벤트는 `negotiation`, `yield`, `wait_start`, `lane_closure`, `zone_lock`, `zone_unlock`, `collision`, `risk`. `duplicate_execution` 및 `state_confusion`은 확인된 경우에 기록한다.

관측 순서가 바뀌어도 작업 ID와 시각으로 연결한다. 하나의 요청에 종결 행이 둘이면 진단과 미종결로 집계한다. timeout이 실행기의 최종 판정이면 늦은 backend 결과는 `late_backend_result`로 보존한다. transcript의 untimed `verification`은 historical 전용이며 `timestamp:null`, `clock_type:"unknown"`이다.

```json
{"schema_version":1,"run_id":"demo-fsm","scenario_id":"S01","backend":"fsm","environment":"demo","evidence_type":"fixture","source_sha":"fixture","config_id":"demo","robot_count":1,"robot_id":"robot1","task_id":"t1","event_type":"request","timestamp":0,"clock_type":"monotonic"}
```

`--mapping examples/mapping.json`은 필드명, 상수 기본값과 상태 매핑을 적용한다. 파일별 매핑이 다르면 각 입력을 별도로 정규화해 JSONL로 저장한 후 함께 제출한다. 증거 유형과 원본 SHA는 원본 데이터 근거로 제공한다.

## 2차 계측과 Dashboard

`measurement_stage`는 preliminary(기본값) 또는 final이다. 같은 run_id 안에서 값이 같아야 한다. 기존 S01 입력은 preliminary로 해석한다. fixture/mock/historical은 final로 지정할 수 없다. 집계는 기존 환경·SHA·config·clock 키와 단계까지 일치해야 한다.

- `action_start`, `action_terminal`은 관측된 MoveTo UUID와 상태를 제공한다. 권위 있는 작업 terminal은 별도로 제공한다.
- `pose_sample`은 frame_id, x/y(m), source_stamp_s가 선택적으로 있다. 이동 거리 계산에 사용하려면 robot_id와 task_id가 검증되어야 한다.
- `clock_sample`은 ros_sim 시간 및 epoch를 가진다. TF/odom/Action 구독은 입력 header stamp와 monotonic 수신 시간을 보존한다. 입력 header stamp 차이만으로 장애로 판정하지 않는다.
- `duplicate_request`, `request_recovered`, `request_uncertain`은 명시적으로 관측한 producer 이벤트다. 동일 event_id의 재전송 제거와 애플리케이션 중복 요청 판정은 별도다.
- Dashboard는 기존 `metrics.json`의 `runs[].metadata/metrics/robots`와 `comparisons`, `comparison.csv`의 기존 열 및 SVG 파일을 계속 사용할 수 있다. 새 `measurement_stage`, 로봇별 `requested_tasks` 및 표본 coverage를 선택적으로 소비한다. 요청 로봇과 실제 배정 로봇은 각각 별도 값이다.
- 2차 run manifest의 `runs[]`는 실행/사전 점검 ID, 결과, 순서, 환경, UTC 창과 load/RAM을 포함한다. BLOCKED는 모션 발생 이전의 선행 조건 검사로 성능 지표 입력에서 제외한다.
