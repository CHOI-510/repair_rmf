# Level 2 결과 · PARTIAL

repair_rmf 기준 `564c440`, 협동3 main `fccb66f`, Draft PR #28 브랜치 `aadd520`.

| 항목 | 결과 |
|---|---|
| Python 컴파일 및 시험 graph 구조 | PASS |
| Jazzy RMF 실행 전제 | BLOCKED · Docker 실행 파일과 호스트 RMF 패키지 부재 |
| 다중 로봇 등록·이동 및 종료 | 실행 미검증 · disjoint 검증기 작성 |
| Schedule participant, 교통 협상 및 충돌 방지 | 미검증 |
| 취소, stale/offline, 복구 분리 | 다중 로봇 미검증 |
| Lane Closure, 장비 인터락, YIELDING | 미검증 |
| 정비소 graph | 미검증 · 최신 설정 읽기 완료 |

협동3 최신 main의 지도 해상도 0.05 m, 원점 (-21, -13), robot1 초기 자세 (-15.5, -7.7, 1.5708), Nav2 footprint ±0.52 × ±0.42 m. 0.87 m vicinity에는 미실측 여유 0.2 m가 포함된다. locations.yaml의 임시 좌표와 형상 미정 장비 구역은 운영 경로의 근거에서 제외한다.

12월 15일에는 Isaac에서 좌표계·초기 자세·TF 및 footprint를 대조하고, 검증된 구간별 Nav2 경로와 RMF itinerary를 비교한다. 별도 세션에서 두 로봇의 교차로와 병목 진입 순서, 취소 뒤 정지 및 장비 잠금 중 재진입 차단을 관측한다.

독립 Lane Closure 정책 단위 테스트 3개 통과 범위는 중복 이벤트, 중첩 차선, 대체 경로 입장 판단, 미확인 상태와 진행 중 예약에 대한 장비 승인 거절, close 오류 전파다. 실제 RMF 바인딩 호출과 재계획은 미검증이다.

호스트 Jazzy 실행 시 검증기는 `uvicorn` import에서 멈췄다. 별도 probe에서 `rmf_adapter` import도 실패했고 `docker` 명령을 찾을 수 없었다. 이 실행에서 ROS 자식 프로세스를 시작하지 않았다.

`check_map.py`로 최신 협동3 설정의 waypoint 18개를 반경 0.67 m와 보수적인 셀 여유로 검사했다. 18개 모두 정적 free였다. 실측 lane 목록은 제공되지 않아 lane과 실제 연결성은 미검증이다.

## 실제 RMF 재실행 · 기존 Jazzy 이미지

협동3 Fake 소스 `fccb66f`, 기존 이미지 `repair-rmf:jazzy` (`9b04c567fa22`). 앞의 호스트 실행 제약은 아래 컨테이너 검증으로 해소됐다. 네트워크 격리, domain 141, CPU, wall time. 런타임에 Fake 의존 패키지 3개만 빌드했다.

| 시나리오 | 판정 | 실제 관측 |
|---|---|---|
| disjoint | PASS | Schedule의 별도 robot1/2 participant ID 확인. 서로 다른 task와 MoveTo UUID, 두 Action 실행 구간 중첩, 각각 3.000 m 변위, Action SUCCEEDED 및 RMF completed 확인 |
| lane-closed | PASS | 실제 FleetUpdateHandle로 차선 4–7 폐쇄. robot1 waypoint 4 → 5 → 3 및 task completed |
| lane-reopen | PASS | 폐쇄 후 open 호출. robot1 waypoint 2 → 3 및 중앙 통로의 pose 표본 확인. RMF가 같은 직선 위의 중간 waypoint 6을 별도 콜백으로 내보내지 않았다 |
| crossing | FAIL · Fake 간격 | 양방향 작업과 Action은 완료. pose 표본 최소 간격 0.000 m. 수집된 NegotiationNotice/Conclusion 0건. 협상 발생·충돌 방지·YIELDING 입증 실패 |
| cancel | PASS | robot1 RMF canceled와 Action CANCELED, 종결 뒤 0.5 s pose 안정 확인. robot2는 3.000 m 이동 및 완료 |
| offline | PASS · 영향 분리 | robot1 Fake 일시 중단으로 pose offline 및 RMF 취소 확인. Fake 재개 후 Action CANCELED와 종결 뒤 pose 안정 확인. robot2는 3.000 m 이동 및 완료 |

offline 주입 중 즉시 정지를 입증하지 않았다. 중단한 Fake를 재개하면 취소가 전달되기 전 보간이 진행될 수 있다. 폐쇄 시험 서비스는 합성 그래프에서 RMF API를 호출한다. 실제 장비 승인과 예약 연동, 우회 없는 차선의 실패 처리와 재진입 차단은 미검증이다. 각 최종 시나리오에서 launch 자식 4개 정상 종료를 확인했고, 검증 컨테이너가 제거됐다. 실행 원본은 로컬 임시 runtime에만 보존했다.

## 3차 · domain 152 · 기존 이미지

| 시험 | 반복·실패 | 관측 |
|---|---|---|
| 기존 양방향 병목, 기존 Fake | 1회·1 실패 | 중심 간격 0.000 m. RMF itinerary에 약 8초 출발 지연과 다른 participant에 대한 dependency가 있었지만 Fake가 콜백 즉시 이동 |
| 기존 병목, RMF 출발 시각만 적용 | 3회·3 실패 | 보존한 pose stamp를 보간해 다시 비교해도 세 번 모두 0.000 m. 끝시각과 속도 프로파일도 맞춰야 하며 상대 로봇의 경유점이 목표라는 경로 구조가 남음 |
| 기존 병목, itinerary 기반 Fake | 3회·3 실패 | 중심 간격 0.000 m. 두 작업은 완료. 한 예에서 동쪽 대기점의 실제 pose가 겹쳤다. 종료점 점유와 실제 itinerary/갱신의 관계는 추가 검증 필요 |
| 출구 분리 교차로, itinerary 기반 Fake | 최종 3회·0 실패 | 중심 간격 2.683 m씩, footprint 여유 약 1.343 m. 실제 RMF traffic dependency 대기와 해제 후 정해진 출구까지 이동 및 종결. 선행 계측 실행 3회도 통과(2.683, 2.683, 2.663 m) |
| disjoint, close/open, cancel, offline | 각각 1회·0 실패 | 기존 성공 동작 회귀 통과 |

실제 토픽은 `/rmf_traffic/itinerary_set`, `/rmf_traffic/itinerary_delay`, `/rmf_traffic/negotiation_notice`, `/rmf_traffic/negotiation_conclusion`이다. 교차로는 native `waiting for traffic` 및 `done waiting for traffic` 근거로 **RMF 계획 기반 조율**을 확인했다. Notice/Conclusion은 0건이므로 명시적 협상 라운드는 미입증이다. 실험 결과에 각 로봇별 RMF 대기 원인과 시각을 기록하며 협동3 YIELDING 발행은 아직 연결하지 않았다. Activity는 EFC의 실행 객체로 검증하며 전송 가능한 Activity UUID는 별도 확보하지 않았다.

시각 기반 Fake는 최초 itinerary 구간을 선형 보간하며 이후 delay와 재계획을 실시간 재생하지 않는다. 10 Hz pose의 공통 시간 표본으로 거리만 평가한다. 이 조건과 분리된 출구 구조에서 얻은 결과를 실제 Nav2의 물리 안전으로 일반화할 수 없다. 폐쇄 시 우회 불가, 장비 승인 실연동, 공유 통로에서의 취소·offline 후 교통 재개는 미검증이다.

## 최종 독립 검증 · domain 152 · 기준 2078ec0

| 항목 | 실제 결과 |
|---|---|
| 명시적 협상 관측 | 겹치는 Schedule trajectory를 4회 주입해 모두 실제 Notice와 동일 conflict version의 Conclusion을 수신했다. 4회 모두 `resolved=false`. 최종 주입의 계획 최소 중심 거리 0.000 m, 실제 정지 pose 간격 3.000 m, MoveTo 0건 |
| active 계획 교체 | 1회 PASS. robot1 plan 0 → 1 수신 후 구 MoveTo ABORTED, RMF 작업 canceled, 새 pose 안정 확인. robot2는 독립 작업 완료 |
| 양방향 병목 안전 거절 | 최종 1회 PASS. 초기 계획 최소 간격 0.000 m, 실측 표본 3.000 m. robot2 clearance 미확보로 대기 후 취소. robot1은 검증기가 종료를 위해 취소. 초기 시도는 robot2 거절 후 robot1 terminal 대기가 timeout되어 정리 절차를 고쳤다 |
| 출구 분리 교차로 | 최종 동작 2회 PASS, 각 2.683 m. 둘 다 RMF native 대기·해제 관측. 사이 한 번은 Schedule query 등록 timeout으로 주행 전 중단. 재실행 성공 |
| disjoint, close/open, cancel, offline | 각각 1회 PASS |
| 단위 검사 | 7개 PASS |

협상 토픽 `/rmf_traffic/negotiation_notice`, `/rmf_traffic/negotiation_conclusion`의 publisher QoS는 RELIABLE/VOLATILE이다. itinerary Set과 Delay는 RELIABLE/TRANSIENT_LOCAL이었다. 구독 증거는 실제 Schedule 토픽에 한정했다. 명시적 사후 협상 발생은 입증했으며, 협상으로 충돌을 해소하고 로봇이 진행하는 전체 사이클은 미검증이다. YIELDING 신규 발행은 없다.

원래 병목의 안전 통과와 지속적인 종료점 점유 해소는 미검증이다. 별도 clearance gate로 진입 거절을 검증했다. TimedFake는 최신 Delay를 읽고 출발 전에 적용하며, 실행 중 같은 plan에 대한 피드백 지연은 기록한다. 재생 시각을 매 업데이트에 강제 동기화한 초기 구현은 순환 지연으로 교차로 2회 timeout을 일으켰다. 새 계획을 받으면 이전 작업을 중단하고 새 EFC 명령을 기다린다. 자동 재출발과 실제 Nav2·장비 연동은 미검증이다.
