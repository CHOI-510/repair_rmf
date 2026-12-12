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

## 최종 확인 · 증거 보존 (2026-12-13)

기준 코드: 협동3 `7e4bf6e`(브랜치 HEAD `4bd9bc1`, 뒤 커밋은 experiments 문서만), repair_rmf `65098e4`(뒤 커밋은 docs 만).

증거는 **작업 PC 에만** 있고 git 에 없다. 루트 `~/repair_rmf_ws/runtime/`.

| 경로 | 내용 | 실행 시점 코드 |
|---|---|---|
| `night/qa/results.md` · `results.json` · `manifest.json` | Codex 6 D1–D5 · D7 · D11. **D3 FAIL** 원본(`D3/sim_tf.log`) | 7e4bf6e + 21d489a |
| `night/qa3/results.md` · `D3/` | D3 재검증 **PASS** | 7e4bf6e + 65098e4 |
| `night/final.console.log` | 단위 28 · PoC1 5/5 · sim 8/8 | 7e4bf6e + 65098e4 |
| `night/p2-lanes-a/console.log` | fsm/rmf · 재시작 · 소유권 · lane · 두 대 | 28753cf · 7e4bf6e 커밋 직전 작업 트리 |
| `night/int5/` · `int5.console.log` | Dashboard · Benchmark 통합 live 3/3 | 21d489a 커밋 직전 작업 트리 |
| `night/p4fsm/` | RMF 미설치 fsm smoke | 9411a13 (7e4bf6e 로는 다시 하지 않음) |
| `preserved/rmf-e2e-*` | Codex 6 의 `/tmp` 결과 사본 (재부팅 대비 · 원본 유지) | 각 `manifest.json` |

D3 원인은 시험 관측기 `scripts/poc3.py watch` 가 기준 pose 없이 READY 를 낸 것이다(제품 코드 아님). 처음 본 같은 실패의 로그는 재실행이 덮어써 남아 있지 않다.

## GPU 노트북에서 이어서 (L2/L3 브랜치는 Isaac 에서 실행한 적 없음)

필요: `~/isaacsim`, Docker, ROS 2 Jazzy + nav2_bringup · robot_localization. 팀 도메인 136 과 다른 사람의 Isaac · ROS 프로세스는 건드리지 않는다.

~~~bash
mkdir -p ~/repair_rmf_l23/src && cd ~/repair_rmf_l23
git clone -b agent/l23-integration https://github.com/CHOI-510/repair_rmf.git src/repair_rmf
git clone -b feat-26-rmf-l23 https://github.com/CHOI-510/rokey10_b2_3rd_project.git coop
git -C src/repair_rmf rev-parse HEAD && git -C coop rev-parse HEAD
./src/repair_rmf/scripts/verify_control_backend.sh "$PWD/coop" "$PWD/runtime/e2e-$(date +%m%d-%H%M)"   # CPU/Fake 로 환경 확인 먼저
~~~

그다음 순서:

1. [LEVEL1_HANDOFF '재현'](../LEVEL1_HANDOFF.md): 이동 없는 관측 (probe · 관측 전용 등록 · 일시정지).
2. [INTEGRATION_PLAN §5](../INTEGRATION_PLAN.md): waypoint 실측 → graph · fleet → `poc3.py preflight`. `verdict: PASS` 전에는 `observe_only` 를 끄지 않는다. clone 브랜치만 위의 L2/L3 로 바꿔 읽는다.
3. 관제는 시험 전용 `db_path` 를 쓴다(이 브랜치는 DB 를 user_version 4 로 올린다). `ownership_db` 에는 같은 경로를 준다.
4. `zone_lanes_file` 은 실측 대응이 생기기 전에는 주지 않는다.
