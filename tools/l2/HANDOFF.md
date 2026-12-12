# 재개 기록

기준 SHA와 결과는 REPORT.md에 있다. 전용 브랜치 `agent/l2-traffic`을 fetch 후 체크아웃한다. README 명령으로 격리 컨테이너에서 disjoint 시나리오를 먼저 실행한다. 실제 RMF 등록, 지정 Task 상태와 MoveTo UUID, pose, 종료를 확인한다. 결과 JSON은 검증기 통과 시에만 생성되며 현재 실측 예시는 없다.

남은 우선순위는 participant와 Schedule 관측, 경로를 검증한 다중 구간 executor 및 충돌 시나리오, cancel/offline 분리, 구역-차선 잠금 도구, 근거 기반 YIELDING, 실제 지도 정적 검사다. `docs/NEXT_STEPS.md`의 기록 규칙은 이번 작업의 `tools/l2/` 수정 범위에 맞춰 이 문서와 REPORT.md에 반영했다.

`lanes.py`와 합성 graph의 `config/zones.yaml`을 추가했다. `PYTHONPATH=tools/l2 python3 -B -m unittest discover -s tools/l2/tests`로 정책 테스트를 실행한다. 실제 FleetUpdateHandle 소유 프로세스에서 API 바인딩과 이벤트 연결을 확인하고, 예약 및 pose를 검증하는 같은 직렬화 경계 안에서 정책을 호출하는 작업이 남았다.

정적 지도 검사에서 waypoint 18개 모두 통과했다. README의 지도 검사 명령을 재사용하고 실측한 링크를 확보하면 `--lanes`로 입력한다. Level 3 예시 레코드는 `fixtures/disjoint.example.json`에 있다.
