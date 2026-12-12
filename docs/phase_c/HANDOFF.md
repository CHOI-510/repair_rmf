# Phase C 인계

[REPORT](REPORT.md) · 이전: [L3 복구](../l3_recovery/HANDOFF.md) · [L2/L3](../HANDOFF_L23.md)

## 되돌리기 단위

| 기능 | repair_rmf | 협동3 |
|---|---|---|
| 소유권 게이트 | 2번째 커밋 `feat(adapter): 관제 원장…` | — |
| lane closure | 28753cf | 7e4bf6e |
| Benchmark · Dashboard | 21d489a | — |
| 관측기 수정 | 65098e4 | — |

## 실행

    scripts/verify_integrated.sh <협동3> <빈 결과 dir>
    scripts/verify_control_backend.sh <협동3> <빈 결과 dir>    # 이전 결과가 있는 dir 를 다시 쓰면 원장이 남아 실패

## 다음 작업

1. 정비소 전체 nav graph · waypoint 대응 (`config/`, `rmf_waypoints`) → D6, 그 뒤 zone↔lane 대응 → D9.
2. `recovery_contract.py` 가 읽는 TRACE 를 본체에서 생성: `tests/control_restart_e2e.py` 에 송신 전 · 응답 전 · booking 저장 전 주입.
3. 로봇별 offline · 개별 취소 영향 분리: `tests/multi_robot_e2e.py`.
4. 열린 요청의 원시 복제 차단: `adapter.RobotUnit.navigate` 에서 task 별 완료 기록, 또는 DDS 접근 제어.
5. 실시간 Benchmark producer: `control_node` · `rmf_backend` 호출 지점은 `tools/benchmark_instrumentation/INTEGRATION.md`.
6. Isaac PoC 3 (INTEGRATION_PLAN §5 게이트).
