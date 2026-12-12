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
