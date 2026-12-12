# L2/L3 본체 통합 인계 · 2026-12-12 밤

브랜치: repair_rmf `agent/l23-integration` · 협동3 `feat-26-rmf-l23` (L1 안정 태그 위). PR 없음, main · PR #28 · 태그는 건드리지 않았다.

## 커밋 (기능별 · 되돌리기 단위)

| 커밋 | 내용 | 끄는 법 |
|---|---|---|
| 협동3 1376812 | C2 요청 원장 · 재시작 격리 | `-p rmf_request_ledger:=false` (rmf 백엔드에서만 동작) |
| 협동3 0095986 | C3 동시 transit 1대 | 파라미터 없음 · revert (끄지 말 것) |
| repair_rmf 408d252 | 재시작 E2E | 테스트만 |
| repair_rmf be87fba | C3 로봇별 adapter · 두 대 E2E | `robots` 기본 robot1, `allow_concurrent_motion` 기본 false |

`move_backend` 기본값은 fsm 그대로. FSM 경로 코드는 바뀌지 않았다(DB 에 빈 테이블 `rmf_requests` 가 생긴다 · user_version 2 → 3).

## 검증 (CPU/Fake · Isaac 아님)

| 검사 | 결과 |
|---|---|
| 협동3 ./test.sh · RMF 미설치 fsm smoke (0095986) | 132 passed · T001 PASS |
| fsm · rmf 백엔드 E2E / 관제 SIGKILL 재시작 / 두 대 | 8/8 · 4/4 · 4/4 PASS |
| repair_rmf 단위 · PoC 1 E2E · sim time E2E | 19 · 5/5 · 8/8 PASS |

    scripts/verify_control_backend.sh <coop> <dir>   # fsm · rmf · restart · multi
    scripts/verify_sim_tf.sh <coop> <dir>
    scripts/verify_poc1.sh --case all --evidence <dir>   # 컨테이너 안에서

## 알아 둘 동작

- 원장에 닫히지 않은 요청이 있으면 그 로봇은 transit 을 잡는다. 그동안 **다른 로봇의 RMF 이동과 동선 구역 장비 명령도 막힌다.**
- 해제는 그 로봇에 다음 이동(소환 등)이 들어올 때 확인한다. 자동 해제 타이머는 없다.
- booking 증거가 끝내 없으면(응답 유실 + relay 에도 없음, 또는 RMF 재시작) 계속 격리한다. 사람이 로봇 정지와 RMF 작업 부재를 확인한 뒤, **관제를 끄고**:

      sqlite3 ~/.ros/repair.db "UPDATE rmf_requests SET phase='terminal', final_status='operator_cleared', released_at=strftime('%s','now') WHERE released_at IS NULL AND request_id='<로그의 키>';"

- 원장 scope 는 `fleet:ROS_DOMAIN_ID`. 다른 도메인으로 다시 켜면 격리가 복원되지 않는다.

## 남은 작업 (파일 · 함수)

### C2 잔여
- 작업 접수 단위 중복 방지: `control_node.on_work_request` · `on_summon`. `WorkRequest` · `Summon` 에 요청 ID 가 없어 `repair_interfaces` 변경 승인이 필요하다. 현재는 `_validate` 의 작업장당 1건 제한뿐.
- 재시작 뒤 `RepairDB.abort_unfinished` 는 작업을 CANCELED 로 닫는다. 격리 중인 원장 행과 작업 기록의 연결 표시는 없음.
- 로봇 위치 복원 없음: 재시작 직후 `RobotHandle.location` 은 home 이다 (기존 동작). 격리 해제 뒤 첫 이동까지 home 예약이 남는다.
- L3 `RequestLedger.observe`(relay 상태 저장)는 옮기지 않았다. 장기 작업 이력이 필요하면 `rmf_backend.RmfIo._on_task` 에서 호출.

### C3 잔여
- 제한 해제 조건: 양방향 병목에서 협상으로 충돌을 해소하는 전체 사이클 PASS + 실측 graph. 그때 `reservations.start_transit` 의 `self.transit - {robot_id}` 와 adapter `allow_concurrent_motion` 을 함께 바꾼다.
- 대기 중인 로봇은 `WAITING` 으로만 표시. YIELDING 미발행 (`rmf_backend._drive` 의 대기 루프가 후보, 협상 근거 필요).
- 두 대 E2E 는 서로 떨어진 직선 2개(`config/fake2.*`)다. 교차 · 병목 · 한 대 offline 은 본체로 미검증.
- `control_backend.launch.py config:=fake2 robots:=robot1,robot2`. Isaac 용 fleet/graph 는 없음.

### C5 자동 배정 · Compose (미구현)
- 이유: Dispatcher 가 배정한 작업은 관제의 `try_acquire` · `start_transit` 를 거치지 않아, 장비가 로봇 동선 구역을 잠근 채 로봇이 움직일 수 있다. 그래서 `accept_dispatched_tasks` 를 켜는 선택지도 넣지 않았다 (`adapter.set_available` 는 False 고정).
- 순서: (1) `control_node.on_work_request` 에서 rmf 일 때 배정은 기존 `allocator.pick`, 이동만 RMF 로 유지(현재 동작) (2) Dispatcher 를 쓰려면 배정 결과를 받은 뒤 **이동 시작 전에** 관제 승인을 받는 단계가 필요: adapter `navigate` 에서 `/repair_rmf/motion_grant` 를 기다리고 `rmf_backend` 가 `try_acquire`+`start_transit` 뒤 승인 (3) 그 다음 `dispatch:=false` 파라미터.
- Compose/Custom Action: `adapter.RobotUnit.tick` 의 unsupported callback. 장비 executor 는 `equipment.command` 의 인터락을 통과해야 한다. 참고 `tools/l3/task_management/task_client.compose`, `fake_fleet.py` (1c7210e).

### C4 Lane Closure ↔ 장비 인터락 (미구현)
- 가능 범위 확인 결과: `tools/l2/lanes.py` 단위 5개 PASS(2078ec0). 본체 결합은 zone↔lane index 대응이 필요하고 실측 graph 가 없어 넣지 않았다.
- 현재 보호: 잠긴 구역이 있으면 RMF 요청 보류, RMF 이동 · 정지 미확인 중에는 동선 구역 잠금 거절 (`reservations.lock_zones`/`start_transit`). Lane Closure 는 우회 계획용 추가 기능이며 이 보호를 대체하지 않는다.
- 구현 지점: INTEGRATION_PLAN 3절 C4 의 토픽 계약. `adapter.FleetAdapter` 에서 `ZoneLanes(self.fleet.more(), zones, lane_count, names)`, 파라미터 `zone_lanes:=false`.

### C1 계측 호출 (미적용)
- 원격에 Copilot 의 독립 모듈 브랜치가 없어 인터페이스를 추측하지 않았다. 모듈이 오면 넣을 위치:

| 이벤트 | 파일 · 함수 |
|---|---|
| request / request_accepted | `control_node.on_work_request` · `on_summon` |
| cancel_requested | `control_node.on_task_cancel` · `on_estop` |
| assigned / start / terminal | `scenario_fsm.ScenarioRunner._run` · `SummonRunner._run` |
| request_recovered / request_uncertain | `rmf_backend._restore` · `_drive`(응답 없음) · `_confirm_stop` |
| wait_start (다른 로봇 · 잠긴 구역) | `rmf_backend._drive` 대기 루프 |
| zone_lock / zone_unlock | `reservations.lock_zones` · `unlock_zones` |
| action_start / action_terminal / stop_confirmed | `adapter.RobotUnit.on_goal` · `on_result` · `rmf_backend._release` |
| fault_detected / recovered | `adapter.RobotUnit.tick` (TF_POSE 전환) |

### 기타
- Codex 6 의 통합 E2E 도구는 아직 반영 대상이 아니다. 위 E2E 4종이 비교 기준.
- PoC 3 (Isaac) 는 L1 태그 / `agent/l1-integration` 으로 진행한다. 이 브랜치는 Isaac 에서 쓰지 않는다.

## L3 운영 DB · 복구 (2026-12-12 추가)

C2 를 보강하고 장비 잠금 영속화 · 재실행 감지를 넣었다. [REPORT](l3_recovery/REPORT.md) · [HANDOFF](l3_recovery/HANDOFF.md)
