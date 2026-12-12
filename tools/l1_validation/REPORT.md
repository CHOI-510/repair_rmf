# L1 검증 결과

fetch 기준 repair_rmf `564c440`, 협동3 `aadd520`.

캐시된 `repair-rmf:jazzy` 이미지와 네트워크 격리 컨테이너를 사용했다.
협동3 소스는 기준 커밋의 Git archive를 별도 runtime에 풀었다. 12개 패키지 빌드가 완료됐다.

| 실행 | 결과 |
|---|---|
| 최신 PoC 1 실제 RMF + Fake robot1 E2E | 5/5 PASS. 이동·완료, 취소·정지, MoveTo 실패, timeout, active task 중 stale. 각 사례의 launch 프로세스 3개 정상 종료 |
| 기존 repair_rmf 전체 단위 | 13/13 PASS. 중복 activity, 늦은 goal 수락과 결과, 수락 전 Stop 슬롯 포함 |
| FSM/RMF Fake 통합 | 8/8 PASS. 양쪽 소환·복귀·비상정지·재개. RMF 완료 3건 및 취소 1건 |
| PoC 3 Fake 관측·보고 | 1/1 PASS. fresh TF/odom 수집 및 발행 중단 뒤 clock_stopped 전환 표시 |
| 이전 별도 회귀 | CPU Fake TF 5 PASS, 격리 DDS Fake tf2 1 PASS |

실패 주입에서 Fake 위치는 3.000 m 이동했고 Action은 ABORTED/false,
RMF는 canceled로 끝났다. stale 중 신규 요청 거절과 fresh 복구 후 재가용 상태를 확인했다.
이전 motion 결과 무시는 단위 테스트 범위이며 UUID 교차 주입 E2E는 미검증이다.

odom 단독 중단, RMF/Action 지연·유실, 실패 후 새 요청, cancel timeout,
pause 중 신규 요청 차단, RMF 중단 및 관제 재시작 후 task·예약은 미검증이다.
Isaac 순간 tf_stale 원인, PoC 3 전체 preflight 및 이동·취소도 미검증이다.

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
