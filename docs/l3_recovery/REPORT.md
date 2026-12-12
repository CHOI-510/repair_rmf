# L3 운영 DB · RMF 예약 복구 통합 보고 · 2026-12-12

협동3 `feat-26-rmf-l23` 9411a13 (기준 `feat-26-rmf-level1` 5a53689 위, C2 1376812 · C3 0095986 포함). L3 참고 b47deed(코드는 1c7210e 와 같음). CPU/Fake 이며 Isaac · 실장비 · 물리 정지의 근거가 아니다.

## 1. RepairDB 와 L3 원장

| 항목 | L3 `request_ledger.py` | 협동3 통합 |
|---|---|---|
| 파일 | 독립 SQLite | 관제 DB(`RepairDB`)의 `rmf_requests` 표 · 같은 연결 · `transaction()` |
| 내구성 | synchronous=FULL | 원장을 쓰면 연결 전체를 FULL |
| 상태 | new → submitting → accepted/uncertain → terminal | 같음 + `released_at`(정지 확인) · `task_id` · `robot_id` · `destination` |
| 책임 | 요청 1건의 단일 전송 | 전송 · 격리 · 해제 근거. 작업 · 재고 · 장비 이력은 기존 표 |
| `observe` | 상태 저장 | 옮기지 않음 (relay 상태는 메모리) |

식별자: `task_id` 관제 작업 · `request_id` 이동 1회의 논리 키 `task:robot:장소:순번` · `wire_request_id` RMF 로 보낸 UUID · `booking_id` RMF 작업 id.

## 2. 함수 단위 설계

| 단계 | 함수 |
|---|---|
| 접수 → 기록 → 전송 | `RmfBackend._drive` → `_claim`(`RequestLedger.register` · `claim`) → `RmfIo.send(payload, wire)`. 기록 실패면 보내지 않음 |
| 중복 차단 | `register`: 같은 키의 payload · scope 가 다르면 False. `claim`: new 에서만, 그 로봇에 보낸 미종결 요청이 있으면 False (BEGIN IMMEDIATE) |
| 응답 | `acknowledge` / 응답 없음 `uncertain` |
| 재시작 | `_restore`: new · rejected 는 닫음, 나머지는 `hold_transit` + 목적지 예약 + `_cancel_orphans` |
| 대조 · 해제 | `_confirm_stop`: 늦은 응답 또는 relay 라벨 `l3-idem-<wire>` → 취소 → 종결 + goal 없음 + pose 정지 → `_release` → `release` |
| 재실행 감지 | `RmfIo._on_task`(더 새로운 시작 시각) → `_on_replay` → 취소 · `<robot>:replay` transit → `_confirm_replay` |
| 단일 실행자 | `<db>.rmf.lock` flock · DB 를 새로 만든 실행(`ControlNode.db_warning`)은 RMF 이동 거절 |
| 장비 | `EquipmentManager.command` → `_lock_route` → `_save_route`(구동 전 기록) → `_run` 이 결과를 알 때만 `_unlock_route` · 시작 시 `_restore_locks` |

## 3. 보상 책임

| 대상 | 책임자 | 규칙 |
|---|---|---|
| 재고 | 관제만: `on_work_request`(작업 등록과 한 트랜잭션 차감), `ScenarioRunner`(실패 시 `inventory.put`) | RMF · 원장은 재고를 바꾸지 않는다. 재시작으로 중단된 작업은 자동 보상하지 않는다(물건 위치를 모름) · 경고 후 사람이 `inventory_adjust` |
| 로봇 목적지 · transit | 관제 `reservations` + `RmfBackend` | 정지 확인 뒤에만 |
| 장비 동선 구역 | 관제 `EquipmentManager` | 서버가 끝을 알려 준 결과. 모르면 같은 장비의 성공한 명령 |

## 4. 검증

| 검사 | 결과 |
|---|---|
| 협동3 `./test.sh` · RMF 미설치 fsm smoke | 145 passed · T001 PASS |
| fsm · rmf 백엔드 E2E / 두 대 | 8/8 · 4/4 PASS |
| 실제 RMF: 관제 SIGKILL · 재실행 · RMF+관제 재시작 · 수동 해제 | PASS (`tests/control_restart_e2e.py`) |

Crash window

| 창 | 방법 | 결과 |
|---|---|---|
| 기록 후 전송 전 (new) | 원장 seed | 전송 없이 닫음 |
| claim 후 전송 여부 모름 | 원장 seed | 증거 없으면 계속 격리, 두 번 재시작해도 같음 |
| 접수 후 booking 저장 전 | 원장 seed + relay 라벨 (가짜 I/O) | 대조 → 취소 → 정지 확인 → 해제 |
| booking 저장 후 전달 전 | 원장 seed · 실제 RMF SIGKILL | 취소 · 정지 확인 뒤 해제, 새 요청 1건 |
| 거절 기록 후 해제 전 | 원장 seed | 닫음 |
| 복구 도중 종료 | 가짜 I/O 로 두 번 재시작 | 다시 복구 |
| Dispatcher(schedule) · Fleet · relay 재시작 | 실제 RMF SIGKILL | 보류, 재전송 0건 |

단위 seed 는 '그 지점에서 죽었을 때의 원장'을 만든 것이며, 모든 창에서 실제 프로세스를 죽인 것은 아니다.

## 5. 한계

- 원시 Direct 재전송은 **막지 못하고 사후 취소**한다. 로봇이 잠깐 움직일 수 있다. 관제가 그 booking 의 종결을 본 적이 있어야 감지하며, 재실행 격리는 원장에 남지 않아 재시작하면 잊는다. 새 id 의 원시 요청은 감지 대상이 아니다. 실제 차단은 adapter 또는 DDS 접근 제어가 필요하다.
- `WorkRequest` · `Summon` 에 요청 ID 가 없어 작업 접수 단위의 중복 방지는 없다(`repair_interfaces` 변경 필요).
- Dispatcher(자동 배정) 작업은 본체에서 쓰지 않는다. request↔booking 영구 매핑은 관제가 보내는 직접 요청만이다.
- DB 를 새로 만든 실행은 RMF 이동을 거절하지만, 그 다음 재시작부터는 경고가 없다. 손상 복구 뒤에는 로봇 · RMF 작업을 확인해야 한다.
- 장비 결과 미확인 시 유지는 **FSM 모드에도 적용되는 동작 변경**이다(더 엄격한 쪽). 차량 · 지게차의 위치 · 화물 상태는 여전히 복원하지 않는다. 관제 재시작 때 장비에 남은 goal 은 취소하지 않는다.
