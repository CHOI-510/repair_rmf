# 통합 작업 지시서 (Phase C · D) · 2026-12-12 1차 고정

Phase C · D 는 **구현하지 않았다.** 담당자는 사용자가 다시 배정한다. 아래 '담당 제안'은 제안일 뿐이다.
L1 안정 지점은 태그 `rmf-l1-stable-20261212` (두 저장소). 상태 · 결과는 [NEXT_STEPS](NEXT_STEPS.md).

## 0. 공통 규칙

- 고정 SHA 만 섞는다. 이후 push 는 다음 라운드에 다시 고정한다.
- L2 · L3 는 안정 태그 위의 새 브랜치에서만: repair_rmf `agent/l23-integration`, 협동3 `feat-26-rmf-l23`(아직 안 만듦). `agent/l1-integration` · `feat-26-rmf-level1` 에 넣지 않는다 (PoC 3 가 영향받지 않게).
- `tools/` 의 독립 코드는 복사하지 않는다. 검증된 함수는 import 하거나, 아래 지정 파일에 필요한 부분만 옮기고 원본 SHA 를 커밋 메시지에 남긴다.
- 모든 기능은 선택 활성화(기본 off), `move_backend` 기본값 `fsm`, `repair_interfaces` 수정 금지, main push · force push · PR merge 금지.
- 예약 · 인터락 해제 조건(RMF 종결 + move_to 비활성 + pose · odom 정지)을 약화하지 않는다.

## 1. 고정 SHA (2차 고정 · 2026-12-12 밤)

| 대상 | SHA | 1차 고정과 차이 |
|---|---|---|
| L1 안정 (태그 rmf-l1-stable-20261212 · 불변) | repair_rmf 3a42bcb · 협동3 5a53689 | 없음 |
| L1 검증 도구 | e1df6a6 | 없음 |
| L2 교통 | 2078ec05ca055fc680e64c55c999a58232d8a0e6 | c1947fd → itinerary 기반 Fake · 분리 출구 교차로 3/3 · 양방향 병목은 계속 **FAIL** |
| L3 작업 | 1c7210e4bcf5512f28efbb198183a6cb934458b7 | 3cada25 → SQLite 요청 원장 · 중복 publish 방지 · crash window 독립 검증 완료 |
| Benchmark | 6a7b3f1b33f071095fcd8191acc51cef6310bd30 | 없음 |
| 시각화 | 171b6a76b2d9e7fd9551b30ae42a4e0dc9d1fe89 | 85d8dca → 갱신 (본체 변경 없음) |

고정 뒤 올라온 것(다음 라운드, 섞지 않음): l1-validation 508f74e · l2-traffic ee3338c · negotiation-repro 7a7fe74.

### 2차 구현 상태 (agent/l23-integration · 협동3 feat-26-rmf-l23)

| 항목 | 상태 | 남은 것 |
|---|---|---|
| C2 요청 원장 | **구현 · CPU/Fake PASS** | [HANDOFF_L23](HANDOFF_L23.md) |
| C3 다중 로봇 adapter | **구현 · CPU/Fake PASS**, 동시 이동 1대 | crossing 해결 뒤 제한 해제 |
| C5 자동 배정 · Compose | 미구현 (인터락 우회 문제) | HANDOFF |
| C4 Lane Closure | 미구현 (zone↔lane 실측 없음) | HANDOFF |
| C1 계측 호출 | 미적용 (독립 모듈 원격에 없음) | HANDOFF |

아래 3절은 1차 작성본이다. 완료 · 변경된 항목은 위 표와 HANDOFF 가 우선한다.

## 2. 의존 순서

    L1 (완료) → PoC 3 (Isaac, robot1)
              → C1 계측 이벤트 → C2 요청 중복 방지 → C3 다중 로봇 Fleet → C4 Lane Closure ↔ 인터락
                                                    → C5 자동 배정 · Compose · Custom Action
              → C6 시각화 (읽기 전용, 독립)

C5 의 dispatch 는 C2 와 C3 뒤에만 켠다. C3 의 동시 이동은 crossing 이 통과하기 전에는 켜지 않는다.

## 3. 브랜치별 작업 지시

### C1. Benchmark 이벤트 (담당 제안: Codex 4)

| 항목 | 내용 |
|---|---|
| 통합할 SHA | 6a7b3f1 (`tools/l3/benchmark/` 는 그대로 사용) |
| 변경 파일 · 함수 | 협동3 `control_node.py`: `on_work_request`, `on_summon`, `on_task_cancel` / `scenario_fsm.py`: `ScenarioRunner._run`, `SummonRunner._run` / `rmf_backend.py`: `RmfIo.send`, `RmfBackend._drive` / `reservations.py`: `try_acquire`, `lock_zones`, `unlock_zones` / repair_rmf `adapter.py`: `navigate`, `on_goal`, `on_result`, `stop_motion`, `tick`(stale 전환) |
| 인터페이스 | 새 모듈 1개씩의 `emit(event_type, **ids)` → `std_msgs/String` `/benchmark/events` (JSON, `tools/l3/benchmark/DATA_SCHEMA.md`). 파라미터 `benchmark_events:=false` 기본 |
| 테스트 | `cd tools/l3/benchmark && python3 -B -m unittest discover -s tests -v` · 협동3 `./test.sh` · off 상태에서 토픽이 생기지 않는 것 |
| 완료 조건 | request → booking → activity → MoveTo UUID 가 한 task_id 로 연결, terminal 은 요청당 하나 |

### C2. 요청 중복 방지 · 불확실 요청 복구 (담당 제안: Codex 3) · 현재 **비활성/미해결**

| 항목 | 내용 |
|---|---|
| 통합할 SHA | 3cada25 (`tools/l3/task_management/scenarios.py`, `task_client.py` 의 `compose`, `send`) |
| 근거 | Jazzy Direct API 가 종료된 booking 의 같은 request_id 를 다시 받아 task 를 두 번 시작했다 (L3 REPORT, FAIL) |
| 변경 파일 · 함수 | 협동3 `repair_database/repair_database/db.py`: `RepairDB._migrate` 에 `rmf_requests(key PK, payload_hash, request_id, booking_id, state, robot_id, goal_reservation, updated_at)` 추가 / `rmf_backend.py`: `_drive` 가 `io.send` **전에** 행을 저장, 응답 후 booking_id 갱신 / `control_node.py` 시작 시 미종결 행을 읽어 `RmfBackend._unconfirmed` 와 `reservations` 를 복원 |
| 인터페이스 | key = `(task_id, robot_id, 단계 순번, attempt)`. 같은 key·다른 payload 는 거절. 같은 key 재호출은 재전송하지 않고 기존 booking 조회 |
| crash window | (a) 저장 후 send 전 (b) send 후 응답 전 (c) 응답 후 booking 저장 전. 셋 다 '작업이 있을 수 있음'으로 격리하고, `/repair_rmf/task_states` 또는 RMF 조회로 확인되기 전에는 재전송 · 해제 금지 |
| 이미 있는 것 (L1) | `rmf_backend.Pending`: 프로세스가 살아 있는 동안의 늦은 응답은 취소 · 정지 확인 후 해제 |
| 테스트 | `repair_control/test/test_rmf_backend.py` 에 (a)(b)(c) 재시작 사례 · `repair_database/test` 마이그레이션 · L3 `duplicate` 시나리오 재실행 |

### C3. 다중 로봇 상태 · 명령 소유권 · Fleet Adapter (담당 제안: Codex 2) · 동시 이동 **비활성**

| 항목 | 내용 |
|---|---|
| 통합할 SHA | c1947fd (`tools/l2/verify.py`, `config/`, `check_map.py`). `tools/l2/adapter.py` 의 `Robot(FakeFleet)` 상속은 **복사 금지** (초기화 우회) |
| 변경 파일 · 함수 | repair_rmf `adapter.py`: `FakeFleet` 를 `Fleet`(adapter, add_easy_fleet, 타이머) 와 `RobotUnit`(inbox, motion, update_handle, ActionClient, tf, pose 상태) 로 분리. 옮길 메서드: `tick`, `navigate`, `on_goal`, `on_result`, `request_action_cancel`, `stop_motion`, `fail`, `cancel_task`, `sync_pose_status`, `set_available`. 상수 `ROBOT` → 파라미터 `robots:=robot1` / `config/*.fleet.yaml` robots 에 robot2 / `launch/control_backend.launch.py` 에 `robots` 인자 |
| 유지할 것 | steady clock 감시 타이머, `require_odom=True`, 비종결 결과에서 슬롯 유지, stale 시 `override_status('offline')` |
| 소유권 | 로봇별 세대 번호. RMF 모드 로봇에는 관제 FSM 이 move_to 를 보내지 않는다 (현재: backend 는 관제 전체에 하나) |
| 안전 게이트 | 현재 adapter 는 robot1 만 등록하므로 두 대 동시 RMF 이동이 구조적으로 불가. robot2 를 등록하는 커밋에 **동시 transit 1대 제한**(`reservations.start_transit` 에서 `self.transit - {robot_id}` 있으면 False)을 같이 넣는다. crossing(pose 최소 간격 0.000 m, 협상 메시지 0건)이 해결되기 전에는 제거 금지 |
| 테스트 | `./test.sh` · `tests/sim_tf_e2e.py`(robot1 회귀) · `python3 tools/l2/verify.py --scenario disjoint|cancel|offline|crossing --evidence <dir>` |
| YIELDING | 협상 근거가 관측되기 전에는 발행하지 않는다 |

### C4. Lane Closure ↔ 장비 인터락 (담당 제안: Codex 2) · **미검증**

| 항목 | 내용 |
|---|---|
| 통합할 SHA | c1947fd `tools/l2/lanes.py` `ZoneLanes(fleet_update, zones, lane_count, expected_robots)` · `acquire/release/admits/closed` (단위 3개 PASS, 실제 인터락 결합 미검증) |
| 변경 파일 · 함수 | 협동3 `reservations.py`: `lock_zones`/`unlock_zones` 가 **먼저 권위 있게** 판단하고 결과만 발행 / repair_rmf `adapter.py`: 구독해 `ZoneLanes` 적용 |
| 인터페이스 | `std_msgs/String` latched `/repair_rmf/zone_locks` `{seq, zones:{zone:holder}}`, 응답 `/repair_rmf/lane_ack` `{seq, closed:[...]}`. 파라미터 `zone_lanes:=false` |
| 불변식 | lane close 는 계획 입력일 뿐 승인이 아니다. `lock_zones` 의 transit 거절은 그대로. ack 없음 · 실패는 '닫히지 않음'으로 보고 장비를 승인하지 않는다. 중첩 lane 은 마지막 holder 해제 때만 연다 |
| 선행 | 실측 graph 와 zone↔lane 대응 (없음) |

### C5. 자동 배정 · Compose · Custom Action (담당 제안: Codex 3)

| 항목 | 내용 |
|---|---|
| 통합할 SHA | 3cada25 (`task_client.compose/schemas/validate`, `fake_fleet.py` 는 참고 구현) |
| 변경 파일 · 함수 | repair_rmf `adapter.py`: `set_available` 의 `accept_dispatched_tasks` 를 파라미터 `dispatch:=false` 로 / `add_robot` 의 unsupported callback 을 장비 executor 로 교체, fleet yaml `task_capabilities`·actions / 협동3 `control_node.on_work_request`: rmf 일 때만 booking 경로. `allocator.pick → tasks.create → inventory.take_all → ScenarioRunner.start` 순서와 DB 트랜잭션 보존 |
| 규칙 | 작업마다 backend 고정. 장비 성공은 기존 장비 응답 + 세대 일치 때만. timeout 이면 격리 · 예약 유지. UI/DB 에 RMF `canceled` 와 실제 원인을 같이 기록 |
| 테스트 | `bash tools/l3/task_management/verify_fake.sh <dir>` · `python3 -m unittest -v` · FSM smoke |

### C6. 시각화 (담당 제안: Codex 5)

| 항목 | 내용 |
|---|---|
| 통합할 SHA | 85d8dca `tools/visualization/` (본체 코드 수정 불필요) |
| 인터페이스 | 읽기 전용 구독: amcl_pose 또는 `repair_rmf.tf_pose.attach()`, `/fleet_states`, `/lane_states`, `/repair_rmf/task_states`. `127.0.0.1:8155` 별도 탭 |
| 주의 | 표시는 안전 판단 · 장비 제어에 쓰지 않는다. 공식 API 와 relay 동시 사용은 fan-out 필요(미검증). `attach()` 의 기본 `require_odom=False` 라 표시가 본체보다 관대하다 |
| 테스트 | `python3 -m unittest discover -s tools/visualization/tests -p 'test_monitor.py'` |

### L1 검증 도구(e1df6a6) 와 본체

`tools/l1_validation/` 는 그대로 둔다. 본체의 판정 도구는 `scripts/poc3.py`(읽기 전용)다. L1 쪽에서 가져올 만한 것: `fault_recovery.py` 의 실제 RMF 실패→복구 harness 를 회귀에 추가.

## 4. Phase D · 통합 CPU/Fake 검증 (계획만)

`$W` = 작업 공간 루트(coop/, repair_rmf/). 모두 네트워크 격리 컨테이너, 도메인 141.

| # | 시나리오 | 확인 | 명령 · 상태 |
|---|---|---|---|
| D1 | FSM 전체 사이클 | T001 SUCCESS, 예약 해제 | 협동3 `REPAIR_SMOKE_DIR=<d> ./test.sh --smoke` · **실행함 PASS** |
| D2 | RMF 단일 이동 · 비상정지 | fsm/rmf 8 PASS | `scripts/verify_control_backend.sh $W/coop <d>` · **PASS** |
| D3 | sim time · TF · odom · pause | 이동 · 취소 · stale · 판정 | `scripts/verify_sim_tf.sh $W/coop <d>` · **PASS** |
| D4 | Fleet 단일 장애 | 실패 · timeout · stale | `scripts/verify_poc1.sh --case all --evidence <d>` · **PASS** |
| D5 | RMF 작업 취소(관제 `on_task_cancel`) | 예약 · transit 해제는 정지 뒤 | E2E 신규 작성 필요 · 미검증 |
| D6 | RMF 전체 작업 사이클 | graph 에 작업 지점 필요 | 미검증 (실측 graph) |
| D7 | 다중 로봇 이동 · 취소 · offline | 영향 분리 | `tools/l2/verify.py --scenario disjoint|cancel|offline` (독립 도구 PASS, 본체 미검증) |
| D8 | 교통 협상 | 간격 · 협상 메시지 | `--scenario crossing` · **FAIL, 해결 전 비활성** |
| D9 | 장비 구역 ↔ Lane Closure | 잠금 중 진입 0 | `--scenario lane-closed|lane-reopen` + `test_rmf_backend.py` · 결합 미검증 |
| D10 | 자동 배정 · Compose | 배정 · phase · 종결 | `tools/l3/task_management/verify_fake.sh <d>` · 본체 미검증 |
| D11 | 장애 복구 | RMF/relay/관제 재시작, 응답 유실 | `run_fault_recovery.sh` + 신규 · 미검증 |
| D12 | 중복 요청 | 재전송 · crash window | L3 `duplicate` · **FAIL** |
| D13 | FSM/RMF 명령 소유권 | 한 로봇에 goal 하나 | 신규 작성 · 미검증 |
| D14 | Benchmark 이벤트 | 상관 ID | `python3 -B benchmark.py <runs>/*/events.jsonl --out <d>` |
| D15 | Dashboard 상태 | booking · pose 나이 | `tools/visualization/tests/live_fake_smoke.py` · 본체 미검증 |

## 5. 내일 Isaac (PoC 3) · 이동 전 게이트

현재 **이동 불가**: `graph_measured` 미충족(실측 waypoint 는 charge_A 하나), Isaac 용 fleet/graph 없음, Isaac 의 odom 조건 · 순간 tf_stale 미관측. 게이트를 우회하지 않는다.

1. [LEVEL1_HANDOFF 의 '재현'](LEVEL1_HANDOFF.md) 대로 스택을 올린다. clone 은 `-b feat-26-rmf-level1` + 이 저장소 `-b agent/l1-integration`.
2. 두 번째 waypoint 를 장면에서 실측해 `measured.json` · `isaac.graph.yaml`(charge_A ↔ 새 지점) · Isaac fleet yaml 을 만든다.
3. schedule 과 adapter 는 `use_sim_time:=true`, adapter 는 `pose_source:=tf observe_only:=true goal_timeout_sec:=<경로 길이에 맞춤> fake_battery_soc:=1.0`.
4. preflight (이동 없음):

        source scripts/env_poc.sh
        python3 scripts/poc3.py preflight --graph isaac.graph.yaml --measured measured.json --out runtime/poc3

   `verdict: PASS` 가 아니면 observe_only 를 끄지 않는다.
5. 관측: adapter 로그의 `TF_POSE` 줄에서 `tick_gap` 확인. 큰 gap(≳0.3 s)과 함께면 executor 정체(가설 A), 작은데 age 가 크면 전달 지연. `odom_stale` · `no_odom` 오탐 여부도 본다.
6. PASS 뒤에만 observe_only 해제. 터미널 1 에서 판정 도구를 `READY` 까지 띄우고, 사람이 관제 `/robot/summon` 으로 요청:

        python3 scripts/poc3.py watch --mode move   --target X Y YAW --out runtime/poc3
        python3 scripts/poc3.py watch --mode cancel --target X Y YAW --out runtime/poc3

   `UNVERIFIED` · `keep_reservation: true` 면 다음 이동 금지. FSM 복귀 절차는 로드맵 L1 절.
7. 관제를 `move_backend:=rmf rmf_pose_source:=tf` 로 Isaac 에 붙이는 것은 처음이다 (미검증).
