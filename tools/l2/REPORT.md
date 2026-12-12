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
