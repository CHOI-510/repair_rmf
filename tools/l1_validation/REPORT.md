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

## 3차 검증

기준 repair_rmf `564c440` + 검증 브랜치 `f92cda7`, 협동3 `aadd520`.
캐시 이미지, 도메인 151, LOCALHOST, 네트워크 격리를 사용했다.
예전 PoC 1 launch는 도메인 151에서 시작을 거절했다. 임시 빌드 복사본의
도메인 검사만 151로 바꾸고 재실행했다.

| 항목 | 결과와 관측 |
|---|---|
| Odom 단독 중단 | PASS (관측 도구). TF fresh와 odom 차단이 동시에 관측됨. 본체 신규 요청 차단 미검증 |
| TF 단독 중단 | PASS (관측 도구). clock/odom이 계속 진행하는 동안 tf_stale 전이. 실제 RMF에서는 기존 AMCL Fake 프로세스 일시 정지로 별도 stale 경로를 검증했고 Uncommissioned 거절 및 재가용 확인 |
| RMF 응답 지연·유실 | 미검증 |
| MoveTo 응답 지연·유실, cancel timeout, 이전 결과 | PARTIAL. 기존 motion 단위 테스트의 늦은 수락 및 이전 결과 무시 PASS. DDS 결과 유실과 cancel timeout 미검증 |
| 이동 실패 후 신규 요청 | PASS (실제 RMF Core). ABORTED 뒤 첫 task canceled, 두 번째 task completed 및 복귀 pose 확인. task ID 및 goal UUID 각각 구별 |
| Clock pause 및 reset | PASS (관측 도구). 동일 stamp 반복 발행 중 clock 진행 차단, reset 뒤 초기 측위가 없는 상태 확인. 본체 신규 요청 차단 미검증 |
| RMF 중단·재시작 및 관제 재시작 | 미검증. 정상 종료 후 다음 사례 시작만 관측 |
| 정지 미확인 시 예약 유지 | PASS (기존 관제 단위, 가짜 I/O). 실제 RMF와 관제 재시작을 결합한 검증 미실행 |
| 중복 및 식별자 | PARTIAL. 기존 중복 activity 단위 PASS, 실패→복구의 task/goal UUID 구별 PASS, UUID 교차 주입 E2E 미검증 |

이번 실행은 RMF harness 2개 사례, 기존 단위 10개, Fake 관측 CLI 1개가 통과했다.
Nav2 lifecycle 조회와 MoveTo server 발견을 preflight에 추가했다. Fake에서는
서비스가 없는 상태를 확인했으며 실제 Nav2와 Action 준비 상태는 미검증이다.
preflight는 fleet·활성 task/goal·좌표·명령 소유권·예약 증거가 미완료라 종료 코드 1이다.
move/cancel은 차단 응답만 검증했다. GPU 절차와 본체 인계는 별도 문서 참조.

## 최종 안정 SHA 호환 검증

repair_rmf `3a42bcb`, 협동3 `5a53689`, 통합 계약 `aa9d042`.
두 소스를 Git archive로 풀고 캐시된 이미지에서 네트워크를 격리했다.
안정 인터페이스를 빌드하고 최종 검증 **11 PASS**를 확인했다.

| 검사 | 결과 |
|---|---|
| Fake 건강 상태 preflight | 1 PASS. 실제 ROS 서비스로 7개 lifecycle active, clock·AMCL·TF·odom 수신, 안정 MoveTo 인터페이스 server 발견. 외부 게이트가 미완료여서 preflight는 종료 코드 1 |
| Claude 안정판 `test_poc3.py` | 4 PASS. Fake 이동·취소 수락과 증거 누락, graph 실측 비교 |
| 정적 graph 입력 | 6 PASS. 정상 합성 fixture와 좌표 누락·NaN·범위 밖·점유·중복 키 거절 |
| 실제 shop map + charge_A 단독 | BLOCKED (의도). 실제 지도는 trinary PGM이며 두 번째 실측이 없어 graph를 생성하지 않았다 |
| 이전 관측 CLI 호환 | 안정판 TF 모듈로 기존 관측 CLI 1 PASS |

`scripts/poc3.py` 판정은 관측 창의 새 task와 Action 상태를 이용한다.
task/activity/UUID 귀속, 명령 소유권, 관제 예약을 직접 대조해야 한다.
특히 `keep_reservation`은 로봇 정지와 Action 상태에 근거한 표시이므로 RMF 종결이
불명확하면 값과 관계없이 관제 예약을 유지한다. 위치·방향 허용 오차는 미실측이다.
GPU/Isaac 실행, 실제 Nav2 및 현장 map 정합, 두 번째 waypoint와 실제 이동·취소는 미검증이다.

## PoC 3 주행 준비 보강

기준은 검증 도구 `508f74e`, 안정 `aa9d042`, 협동3 `5a53689`.
안정 archive `3a42bcb`로 실행했으며 `aa9d042`와 런타임 소스·테스트·설정 차이가 없는 것을 확인했다.

- **PASS · 격리 CPU/Fake 11개**. 사전 점검 fixture에서 실제 ROS 메시지의
  map→odom→base_link 합성, map AMCL, clock 진행, fresh odom과 정지 표본,
  lifecycle 7개 active, MoveTo 서버 발견을 한 표본에서 확인했다.
  이동/취소 Fake 판정 테스트와 정적 graph 테스트도 통과했다.
- **PASS · 실제 지도 정적 검사**. 기존 scene 실측 charge_A가 shop 지도 자유 셀
  열 110, 행 414에 매핑됐다(좌상단 기준). 기존 `fake.graph.yaml`의 test_goal은
  현장 실측 근거가 없다. 단일 실측으로 graph 검사가 거절되는 것을 다시 확인했다.
- **BLOCKED · Isaac 주행**. 두 번째 실측, 장면과 map의 변환 및 양방향 경로 검토가
  남아 있다. 실제 초기 자세, 이동, 취소 후 정지 및 재시작 복구는 미검증이다.
  GPU나 Isaac을 가동하거나 이동 요청을 내지 않았다.

보조 preflight는 TF 두 구간의 stamp/age, AMCL frame/stamp/covariance,
odom 선속도·각속도와 정지 표본을 기록한다. AMCL covariance는 진단 증거이며
통과 기준을 임의로 설정하지 않았다. `prepare_graph.py --inspect`는 계측한
좌표의 자유 셀을 점검하며 graph를 생성하거나 승인하지 않는다.

## 세션 종료 확인

검증 기준 커밋은 `1ba24d2`다. 종료 정리에서는 기존 격리 CPU/Fake
11 PASS와 graph 입력의 의도된 차단 결과를 그대로 보존했다. 새 테스트는
실행하지 않았다. 두 번째 실측 waypoint와 양방향 경로 검토가 없어 PoC 3
주행은 **BLOCKED**다. 실제 Isaac 초기 위치, 이동, 취소 후 정지 및
재시작 복구는 미검증이다.
