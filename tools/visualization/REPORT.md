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

## 1차 검증

| 시험 | 결과 |
|---|---|
| HTTP + 단위 | 5개 통과. 상태 스냅샷, 중복/역순, stale/offline, phase/event, map PNG, Benchmark 반환, GET 제한, 종료 확인. 일반 sandbox에서는 loopback이 차단되어 승인된 실행에서 확인했다. |
| Chrome 보조 화면 | Fixture에서 로봇 방향 marker, 별도 계획·관측 경로, WAITING과 명시적 YIELDING, STALE, 잠금, Custom Action, 작업 완료, Benchmark 표와 reconnect 확인. 다른 실행에서 기존 shop.pgm + Fake graph를 Replay로 렌더링하고 다시 연결했다. |
| ROS 155 LOOPBACK | 합성 ROS publisher로 두 Fake pose, trail, WAITING/plan, lane 차단, task 완료/중복 제거, stale/plan 만료, Ctrl+C 종료 확인. 이미 사용 중인 discovery 포트가 없는지 먼저 확인했다. 협동3 전체 Fake E2E와 독립된 시험이다. |
| 실제 Level 3 이벤트 | Codex 3의 로컬 `auto_while_busy.json` 이벤트 네 건을 읽어 robot2 배정, phase 및 완료를 재생했다. `busy.json`에서 최종 canceled와 세 개의 phase details를 확인했다. 원본은 복사하거나 커밋하지 않았다. |
| Benchmark | Codex 4 S01의 커밋된 `metrics.json`을 그대로 가져오고 브라우저 표에서 확인했다. 재측정하거나 성능 수치를 계산하지 않았다. |
| 공식 Jazzy Web | API OpenAPI 경로와 Dashboard HTML 확인. 초기 컨테이너 내 wget probe 실패 후 같은 격리 네트워크 namespace의 Python probe로 HTML을 확인했다. |

초기 브라우저 테스트는 락이 시작되기 전에 대기 제한에 도달해 실패했다. 이벤트 재생 시간을 포함하도록 대기 시간을 늘려 다시 검증했다. ROS 시험에서는 상속된 DDS XML을 감지하여 참가 전에 중단했다. 전용 셸에서 XML을 제거한 후, 별도로 수신한 pose와 plan의 만료가 동일 시점이라는 테스트 가정을 수정하고 통과했다.

1차 종료 시의 미검증 항목은 공식 Dashboard 로그인·협동3 데이터 연결, 실제 Schedule WebSocket, Level 2 협상 및 장비/구역 상태의 실시간 수집, Fake full-stack 재실행, 정비소 graph 실측 정합, Isaac 및 실 장비다. Fixture에 있는 교통 및 장비 상태는 합성 데이터이며 Lane Closure는 보고된 lane 상태다. 물리적 정지 확인에는 별도 증거가 필요하다.

브라우저 캡처는 실행 호스트의 `/tmp/codex5-viz-fixture.png`와 `/tmp/codex5-viz-map.png`에 저장했다. 보고서와 검증 스크립트만 저장소 범위에 유지한다.

## 2차 검증 · 2026-12-12

시작 HEAD `85d8dca`. L1 `f92cda7`, L2 `c1947fd`, L3 작업 `3cada25`, Benchmark `4cc869d`의 보고서와 공개 계약을 읽었다. L2 upstream crossing의 협상 메시지는 0건이었고 Fake 최소 표본 간격도 실패했다. 이번 2차 도구에서 교통 협상과 YIELDING의 성공 판정은 하지 않았다.

| 완료 기준 | 판정 | 관측 |
|---|---|---|
| 서버, Fixture, Replay, 재연결 | PASS | 단위·HTTP 8개 통과. Chrome Fixture에서 상태·Compose, Benchmark 표 및 HTTP 중단/재연결을 확인했다. 정비소 PGM·graph·locations 후보가 있는 Replay 화면도 렌더링했다. |
| 공식 Web 브라우저 | PASS · UI 기동 | 전용 Docker 브리지와 loopback 게시, Alpha의 고정 image 및 bundle URL 치환 사용. OpenAPI와 Chrome에서 실제 Map, Robots, Tasks 탐색 UI를 확인했다. 해당 공식 UI의 RMF live Map/Robot 데이터 연동과 역할별 인증 검증은 미검증이다. |
| 실제 협동3 관제 및 Core | PASS · 단일 로봇 소환 | 기존 S01 runner를 155에서 한 번 호출했다. robot1 Schedule 등록, FleetState, AMCL 이동, RMF underway/completed·배정, 실제 관제 snapshot, runner의 Action 성공 및 종료를 확인했다. 협동3의 일반 WorkRequest 전체 과정과 장비 스냅샷 동작은 미검증이다. |
| 실제 다중 Fake 로봇 | PASS · disjoint | 기존 L2 runner에서 robot1/2 각각 등록·fleet 상태·pose 이동·배정·완료를 observer에서 잡았다. 기존 검증기가 Action 구간 중첩과 각 Fake 변위 및 종료를 확인했다. |
| 실제 Schedule WS, closure 및 우회 | PASS · 합성 graph | 별도 네트워크 없는 컨테이너에서 공식 Schedule visualizer의 robot1 itinerary, closed lane snapshot, 두 participant 등록, 실제 AMCL 변화, task 완료를 받았다. L2 runner가 우회 waypoint와 Action 결과를 확인했다. 실측 정비소 경로, 양보, 실제 장비 인터락은 미검증이다. |
| 실제 Core queue, 배정 및 취소 | PASS · L3 상태 수신 | L3 concurrent runner에서 두 로봇 등록 및 배정, queued·standby·underway, canceled·completed를 확인했다. `--rmf-pose`의 L3 model pose는 실측 위치와 별개다. 별도 Chrome 실행에서도 실제 등록 및 completed 작업 DOM을 확인했고, 종료 뒤 155 DDS 포트가 반환됐다. |
| 장애와 데이터 유효성 | PASS · 회귀 및 ROS 합성 | clock reset 표시와 trail 단절, task 상태 역행 방지, 지연 epoch 및 중복, 변경된 event schema와 일부 누락, STALE/OFFLINE/UNKNOWN을 단위/Fixture로 확인했다. ROS 155 합성 실행에서 별도 robot2 namespace와 pose·lane·task·stale 수신을 확인했다. Isaac clock pause/reset 및 실시간 관제 장애 producer E2E는 미검증이다. |
| Benchmark | PASS · 기존 산출물 가져오기 | Codex 4 S01 metrics, comparison, manifest를 읽어 수치, 근거 분류 및 실행 이력을 표시했다. 새 성능 측정 비교를 산출하지 않았다. |
| Isaac 관측 | PARTIAL · 안내 및 경로 준비 | 검증된 지도·graph 및 TF freshness를 요구하는 읽기 전용 실행과 진단 절차를 준비했다. Isaac 실행 및 주행은 미검증이다. |

지도는 840×520, 0.05 m/px, origin `(-21,-13,0)`이다. shop 변환에서 charge_A `(-15.5,-7.7)`는 픽셀 `(110,414)`이다. 위치·구역의 YAML 후보는 정적 참고다. 실제 주행으로 검증한 lane은 L2의 실험 graph 안에서만 해석한다.

초기 검증에서는 Docker internal 네트워크의 포트 게시, 공식 UI의 로그인 폼 가정, L3 runner의 observer 발견 검사, 컨테이너의 C++ 라이브러리 해석에서 실패했다. loopback 전용 게시, 실제 UI 탐색 요소 검사, 전용 observer만 허용한 임시 guard, 동일 Jazzy 라이브러리 읽기 전용 마운트로 진행했다. 네트워크 namespace 직접 생성은 호스트 권한에서 차단되어 컨테이너로 분리했다. 초기 L3 실행에서는 ros2 run 래퍼 종료 뒤 이 시험의 Schedule과 Dispatcher 자식 2개가 남았다. 소유 런타임 경로를 대조한 두 자식만 정리했고, 임시 실행기에서 해당 실행 파일을 직접 시작하도록 수정한 후 Chrome 재시험과 종료 검사가 통과했다.

새 이미지 빌드, Benchmark 반복, Isaac·GPU·실장비 호출은 없었다. 실행은 한 번에 하나의 호스트 155 Fake runner로 제한했고 Schedule 시험은 운영 네트워크 없는 별도 컨테이너에서 수행했다. Codex 4 작업의 독립 타이밍 원본을 조회하지 않아 벽시계상 겹침 여부는 확인되지 않았다. 측정 자료 생성과 별개인 기능 검증이다. 원본 로그와 화면은 실행 호스트 임시 런타임에만 보존했다.
