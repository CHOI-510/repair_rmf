# RMF Web 및 보조 대시보드 검증

## 공식 구성요소 재사용

호스트의 ROS 2 Jazzy 패키지는 RMF Fleet Adapter Python 2.7.2, Traffic 3.3.3, Visualization Schedule 2.3.2, RMF WebSocket 2.7.2다. Alpha가 사용한 Jazzy API Server와 Demo Dashboard의 고정 digest가 로컬에 있는 것을 확인하고 각각 `--network none`의 임시 컨테이너로 실행했다. API Server OpenAPI 버전은 0.1.0이다. Dashboard 컨테이너의 3000에서 HTML 응답을 확인했다. 보조 화면은 Alpha와 분리해 실행되며, 선택적으로 공식 Schedule WebSocket을 소비한다. [공식 RMF Web](https://open-rmf.github.io/rmf-web/)

| 구성 | 확인한 계약 및 검증 |
|---|---|
| Building Map / Navigation Graph | 설치된 이미지의 `GET /building_map` 확인. 기존 Alpha Office의 지도 검증 재사용. upstream ROS BuildingMap과 Nav Graph는 별도 소스다. |
| Fleet / Robot | 이미지의 `GET /fleets`, `GET /fleets/{name}/state` 확인. 과거 Alpha에서 tinyRobot1/2 pose 변화 관측. 로컬 보조 화면은 `/fleet_states`에서 mode 및 path, 별도 AMCL/TF에서 pose를 취한다. |
| Task | 이미지의 `GET /tasks`, `GET /tasks/{task_id}/state` 확인. 기존 Alpha 공식 API 작업 완료 기록 재사용. adapter 내부 state ingress는 `ws://127.0.0.1:<api-port>/_internal`. 공식 Dashboard의 갱신은 API client의 Socket.IO 구독 경로를 사용한다. 보조 화면은 기존 ROS relay 또는 작업 리포트를 읽는다. [RMF Web API client](https://github.com/open-rmf/rmf-web/tree/main/packages/api-client) |
| Traffic Schedule | 공식 `rmf_visualization`의 trajectory WebSocket. 설치된 launch 인자는 `websocket_port`, 기본 8006. 요청의 `map_name/duration/trim`과 응답 `values[].segments`로 knot를 읽는 보조 어댑터를 추가했다. 실제 Schedule 서버와의 종단 검증은 미수행이다. [공식 trajectory 계약](https://github.com/open-rmf/rmf_visualization#websocket-server-for-custom-uis) |
| Dashboard | 격리 컨테이너 HTML 응답 PASS. Alpha 문서가 기록한 고정 번들의 localhost API URL 치환 문제를 재사용 시 고려한다. 전체 브라우저 로그인과 지도/robot 표시를 이번 공식 시험에서 확인하지 않았다. |

기존 Alpha Office의 REST map/fleet/Patrol/Delivery와 task 완료는 과거 기록이며, 현재 협동3 실행의 검증 결과는 아니다. 과거 Cyclone DDS 조합이 동작했고 Fast DDS에서는 지도 404 기록이 있었다. 공식 Dashboard 사용 시 시연 관람자는 기본 조작 화면을 열지 않고 읽기 전용 보조 링크를 사용한다. 공식 화면을 관람자에게 제공하려면 API의 제어 권한을 제거한 사용자로 검증하거나, 별도 읽기 전용 어댑터의 명시적 GET allowlist만 노출한다. 단순 HTTP GET 허용은 Socket.IO 및 ingress 권한을 규정하지 않으므로, 관람자 앞에 공식 WebSocket이나 API를 열어두지 않는다. 고정 버전의 역할·권한 구성은 검증되지 않았다.

## 이번 검증

| 시험 | 결과 |
|---|---|
| HTTP + 단위 | 5개 통과. 상태 스냅샷, 중복/역순, stale/offline, phase/event, map PNG, Benchmark 반환, GET 제한, 종료 확인. 일반 sandbox에서는 loopback이 차단되어 승인된 실행에서 확인했다. |
| Chrome 보조 화면 | Fixture에서 로봇 방향 marker, 별도 계획·관측 경로, WAITING과 명시적 YIELDING, STALE, 잠금, Custom Action, 작업 완료, Benchmark 표와 reconnect 확인. 다른 실행에서 기존 shop.pgm + Fake graph를 Replay로 렌더링하고 다시 연결했다. |
| ROS 155 LOOPBACK | 합성 ROS publisher로 두 Fake pose, trail, WAITING/plan, lane 차단, task 완료/중복 제거, stale/plan 만료, Ctrl+C 종료 확인. 이미 사용 중인 discovery 포트가 없는지 먼저 확인했다. 협동3 전체 Fake E2E와 독립된 시험이다. |
| 실제 Level 3 이벤트 | Codex 3의 로컬 `auto_while_busy.json` 이벤트 네 건을 읽어 robot2 배정, phase 및 완료를 재생했다. `busy.json`에서 최종 canceled와 세 개의 phase details를 확인했다. 원본은 복사하거나 커밋하지 않았다. |
| Benchmark | Codex 4 S01의 커밋된 `metrics.json`을 그대로 가져오고 브라우저 표에서 확인했다. 재측정하거나 성능 수치를 계산하지 않았다. |
| 공식 Jazzy Web | API OpenAPI 경로와 Dashboard HTML 확인. 초기 컨테이너 내 wget probe 실패 후 같은 격리 네트워크 namespace의 Python probe로 HTML을 확인했다. |

초기 브라우저 테스트는 락이 시작되기 전에 대기 제한에 도달해 실패했다. 이벤트 재생 시간을 포함하도록 대기 시간을 늘려 다시 검증했다. ROS 시험에서는 상속된 DDS XML을 감지하여 참가 전에 중단했다. 전용 셸에서 XML을 제거한 후, 별도로 수신한 pose와 plan의 만료가 동일 시점이라는 테스트 가정을 수정하고 통과했다.

미검증 항목은 공식 Dashboard 로그인·협동3 데이터 연결, 실제 Schedule WebSocket, Level 2 협상 및 장비/구역 상태의 실시간 수집, Fake full-stack 재실행, 정비소 graph 실측 정합, Isaac 및 실 장비다. Fixture에 있는 교통 및 장비 상태는 합성 데이터이며 Lane Closure는 보고된 lane 상태다. 물리적 정지 확인에는 별도 증거가 필요하다.

브라우저 캡처는 실행 호스트의 `/tmp/codex5-viz-fixture.png`와 `/tmp/codex5-viz-map.png`에 저장했다. 보고서와 검증 스크립트만 저장소 범위에 유지한다.
