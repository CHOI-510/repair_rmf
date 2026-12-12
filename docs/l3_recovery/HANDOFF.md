# L3 DB · 복구 인계

브랜치: 협동3 `feat-26-rmf-l23` · repair_rmf `agent/l23-integration`. 설계 · 결과는 [REPORT](REPORT.md), 이전 단계는 [HANDOFF_L23](../HANDOFF_L23.md).

## 커밋 (되돌리기 단위)

| SHA(협동3) | 내용 |
|---|---|
| 1376812 | 원장 · 재시작 격리 (`-p rmf_request_ledger:=false` 로 끔) |
| f3a506c | 식별자 · 결정적 키 · 로봇당 1건 · 단일 인스턴스 · DB 재생성 거절 |
| 42d7258 | 장비 동선 잠금 영속화 · 미확인 시 유지 (FSM 모드에도 적용) |
| 9411a13 | 재실행 감지 · 격리 |

DB user_version 2 → 4. 이전 코드로도 열리지만 새 표는 무시한다(되돌리면 격리 · 장비 잠금 복원이 사라짐).

## 운영자 해제 (관제를 끈 상태에서, 로봇 · 장비 정지와 RMF 작업 부재를 눈으로 확인한 뒤)

    sqlite3 ~/.ros/repair.db "UPDATE rmf_requests SET phase='terminal', final_status='operator_cleared', released_at=strftime('%s','now') WHERE released_at IS NULL AND request_id='<로그의 키>';"
    sqlite3 ~/.ros/repair.db "DELETE FROM equipment_locks WHERE equipment_id='<장비>';"

장비 잠금은 SQL 대신 같은 장비의 명령이 성공하면 풀린다. 원장 해제 SQL 은 E2E 로 확인, 장비 DELETE 는 미실행.

## 남은 작업 (파일 · 함수)

1. 원시 재전송 사전 차단: `repair_rmf/adapter.py` `RobotUnit.navigate` 에서 이미 끝난 task_id 의 재실행 거절 (adapter 담당 · 영속 필요) 또는 `/task_api_requests` DDS 접근 제어.
2. 접수 중복 방지: `control_node.on_work_request` · `on_summon` (`repair_interfaces` 에 요청 ID 승인 후).
3. 재실행 격리 영속화: `request_ledger` 에 재오픈(`released_at=NULL`) 메서드 → `rmf_backend._on_replay`.
4. 장기 상태 이력: `rmf_backend.RmfIo._on_task` 에서 원장 `state_json` 저장. relay 가 재시작하면 종결을 모른다.
5. 장비 재시작 시 남은 goal 취소: `EquipmentManager._restore_locks` 에서 장비 액션 cancel-all.
6. UI 에 격리 · 잠금 사유 표시 (현재 events 로그만).
7. Isaac · 실장비 검증 전부.

## 재현

    cd <협동3> && ./test.sh
    <repair_rmf>/scripts/verify_control_backend.sh <협동3> <결과 dir>     # fsm · rmf · restart · multi
