# repair_rmf 개발 규칙

- 협동3 기준 main은 05e801325d3e02562be722f796016af7d7338b03이며 PR #19를 포함한다. 기존 협동3과 공식 OpenRMF_Jazzy_Demo Alpha 체크아웃은 분리하여 보존한다.
- 2026-12-12 사용자 승인으로 범위를 PoC 2 · 3(robot1 Isaac), PoC 5 · 6(Fake)까지 넓혔다(협동3 이슈 #26). 실 장비는 제외한다. repair_interfaces 는 수정하지 않고, 협동3 변경은 feat-26-rmf-level1 worktree 에서만 하며 main push · force push · merge 는 하지 않는다.
- 독립 PoC의 도메인은 141이며 디스커버리는 LOCALHOST다. 가능하면 네트워크가 격리된 컨테이너를 사용하고 공유 도메인 136 및 팀 서비스에는 접근하지 않는다.
- 이동 백엔드 기본값은 fsm이며 reservations는 같은 동작의 별칭이다(feat-26-rmf-level1, PR #28. 병합 전 협동3 main의 이름은 reservations). RMF 없이 도는 이 직접 주행 경로가 PoC 6 이후에도 기본값이다. PR #19의 목적지 예약, 장비 인터락, 이동 중 경로가 통과하는 잠긴 구역, 취소 확인 전 권한 유지 요구사항은 설계대로 보존한다.
- Action 결과·실제 pose·RMF 작업 상태 및 종료를 각각 확인한다. 창이나 프로세스 기동만으로 통합 성공을 판정하지 않는다. 테스트 결과는 docs/NEXT_STEPS.md와 로컬 evidence에 기록한다.
- 실측 없는 좌표와 단순 Fake 위치를 실제 주행 근거로 사용하지 않는다. 공개 전 분석 문서와 증거 파일을 검토하고 실행 로그, 캐시, 자격증명은 커밋하지 않는다.
