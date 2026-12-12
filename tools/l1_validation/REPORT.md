# L1 검증 결과

fetch 기준 repair_rmf `564c440`, 협동3 `aadd520`.

| 실행 | 결과 |
|---|---|
| 기존 TF/fleet 단위 | 7 PASS |
| 기존 전체 단위 | Jazzy 환경에서 rmf_adapter 누락으로 수집 중단 |
| 신규 CPU Fake TF 회귀 | 5 PASS |
| 격리 DDS Fake tf2 | 1 PASS |
| robot1 읽기 전용 관측 | 빈 도메인에서 0 publisher 및 not_localized 출력 |
| 최신 PoC 1 E2E, FSM/RMF Fake 통합 | 미검증. RMF 및 Docker CLI 부재 |

이전 E2E 5 PASS와 단위 13 PASS는 과거 세션 기록이다. 최신 HEAD에서
정상 이동·완료, 취소·정지, 실패, timeout, stale 중 신규 요청 차단,
중복·늦은 응답 및 이전 task/activity/UUID 무시는 미검증이다.
CPU에서 fresh 복구와 clock reset 뒤 재측위는 확인했다.
활성 task 중 stale, odom 단독 중단, RMF/Action 지연·유실, 실패 후 새 요청,
cancel timeout, pause 중 신규 이동 차단, RMF 중단 및 관제 재시작 후 task/예약은 미검증이다.

내일 실행할 명령은 [README](README.md)의 관측 절차를 사용한다. 실제 이동 전
clock publisher와 전진, 측위, TF/odom freshness, Nav2 lifecycle, Action 서버,
fleet의 robot1 등록/online, observe_only 해제, 활성 작업 부재, 실측 waypoint와
fleet/graph 일치를 확인해야 한다. 현재 graph/fleet은 Fake 구성이다.

이동 성공은 수락된 RMF task, robot1/activity, MoveTo UUID, 실제 map pose 변화,
해당 MoveTo SUCCEEDED 및 success=true, Nav2 설정 또는 명시 인자 기준 위치·방향
오차 충족, RMF completed의 전체 증거를 요구한다.
취소 성공은 수락, 동일 task와 goal의 종결, 후속 goal 부재, fresh TF/odom 정지,
해당 시 예약 유지·해제 확인을 요구한다. 정지 근거가 불명확하면 미검증이며 예약을 유지한다.

본체 변경 후보와 재현 조건은 [README](README.md)에 기록했다.
