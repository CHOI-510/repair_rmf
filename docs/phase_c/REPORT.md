# Phase C 본체 통합 보고 · 2026-12-13

협동3 `feat-26-rmf-l23` 7e4bf6e · repair_rmf `agent/l23-integration` 65098e4. CPU/Fake 만. Isaac · GPU · 실장비 NOT TESTED.

## 선택 활성화

| 기능 | 켜는 법 | 기본 |
|---|---|---|
| RMF 이동 | 관제 `move_backend:=rmf` | fsm |
| 소유권 게이트: 원장에 열린 요청만 MoveTo 실행 | launch `ownership_db:=<관제 db_path>` | 끔 |
| 장비 구역 잠금 → lane close/open | launch `zone_lanes_file:=<yaml>` | 끔 |
| 동시 이동 | adapter `allow_concurrent_motion` | 끔 (협상 미입증) |
| Dashboard | `tools/visualization/serve.py --mode live-fake --domain 141` | 별도 실행 |
| Benchmark | `tools/benchmark_bridge/export_control_db.py` | 실행 후 내보내기 |

소유권 게이트를 끄면 원시 `/task_api_requests` 가 관제를 우회한다(관제는 끝난 booking 의 재실행만 사후 취소). **우회 차단을 전제로 하는 운용은 게이트를 켜야 한다.**

## 연결 내용

- L3: `repair_rmf/ownership.py` + `RobotUnit.navigate`. 원장을 읽기 전용으로 조회하고, 못 읽으면 거절한다.
- L2: `rmf_backend.RmfIo._publish_zones`(`/repair_rmf/zone_locks`) → `FleetAdapter.on_zone_locks` → `zone_lanes.ZoneLanes`(`/repair_rmf/lane_ack`). lane close 는 계획 입력이며 장비 승인 · 진입 차단은 기존 `reservations` 그대로다(ack 를 승인 조건으로 쓰지 않는다).
- Benchmark: 관제 DB 의 저장된 사실만 옮긴다. emitter 25b8b90 · 집계기 6a7b3f1.
- Dashboard: d47e291. `serve.py` 에 `--domain` 만 추가(기본 155).
- 시험 관측기 `scripts/poc3.py watch`: 기준 pose 확보 뒤 READY (간헐 실패 2회의 원인).

## 결과

| 검사 (실행한 SHA) | 결과 |
|---|---|
| 협동3 `./test.sh` (7e4bf6e) | 145 passed |
| repair_rmf 단위 · PoC1 · sim E2E (65098e4) | 28 passed · 5/5 · 8/8 |
| `verify_control_backend.sh` (28753cf): fsm/rmf · 재시작 · 소유권 · lane · 두 대 | PASS |
| `verify_integrated.sh`: Dashboard live · 관측기에 명령 publisher/client 없음 · 원장 → 집계기 | 3/3 PASS |
| Codex 6 실행기 (21d489a) D1 · D2 · D4 · D5 | PASS |
| 〃 D3 (65098e4, 21d489a 에서는 관측기 경쟁으로 FAIL) | PASS |
| 〃 D7 · D11 | PARTIAL (로봇별 offline · 개별 취소 · crash window 전체 미검증) |

`verify_integrated.sh` 를 만든 뒤의 변경은 poc3 와 그 시험뿐이다. FSM smoke 의 RMF 미설치 실행은 이번에 다시 하지 않았다(협동3 변경은 rmf 백엔드 파일 하나).

## 미통합 · BLOCKED

| 항목 | 막는 것 |
|---|---|
| D6 전체 작업을 rmf 로 | 정비소 전체 graph · waypoint 대응(실측) 없음. rmf 는 소환 2지점만 |
| D8 동시 이동 · 협상 | 양보 근거 미입증 → 끔 유지 |
| D9 lane ↔ 장비 | 실측 zone↔lane 대응 없음. `config/fake.zone_lanes.yaml` 은 합성 |
| D10 dispatch · 장비 executor | 본체 미구현 |
| D12 | 같은 요청이 **열려 있는 동안** 온 원시 복제는 게이트를 통과할 수 있다. 접수(`WorkRequest`/`Summon`) 중복 방지는 `repair_interfaces` 변경 필요 |
| D14 | 실시간 producer 없음(사후 내보내기). 협상 · 대기 · lane 이벤트 미기록 |
| D15 | 취소 상태 · freshness 대조는 미실행. 공식 RMF Web 미연결 |

역할: 관제 GUI(repair_web) = 작업 · 장비 제어, 이 Dashboard = 읽기 전용 관측, 공식 RMF Web = 이번에 사용 안 함.
