# 시각화 작업 종료 인수인계

## 저장소 상태

- 브랜치 `agent/rmf-visualization`
- Worktree `/home/eunjeong/repair_rmf_ws/worktrees/codex5`
- 정리 시작 HEAD `171b6a76b2d9e7fd9551b30ae42a4e0dc9d1fe89`
- 이 인수인계 커밋 후 원격과 동기화할 것. 이번 종료 작업에서는 push하지 않는다.
- 변경 범위는 `tools/visualization/`뿐이다.

## 완료 작업

읽기 전용 관측 Dashboard에 RMF Fleet 등록, Schedule 참가자, `/fleet_states`, `/lane_states`, 선택적 공식 Schedule WebSocket, task relay, 협동3 `/control/status`, L1/L2/L3 정규화 이벤트 입력을 연결했다. 실제 위치, Fleet 보고 위치, 계획 경로와 관측 trail을 따로 표시한다. stale/offline/clock reset, 지연 및 중복 이벤트를 처리한다. Benchmark `metrics.json`, `comparison.csv`, `manifest.json` 입력과 화면 내 Benchmark 링크를 준비했다. 정비소 map과 locations는 후보 형상으로 표시한다.

인수인계 세부 내용은 [통합 계약](INTEGRATION.md), 사용법은 [README](README.md), 실행 검증은 [REPORT](REPORT.md)에 있다.

## 검증 결과

- 단위 및 HTTP 테스트 8개 PASS.
- Chrome Fixture/Replay, 정비소 PGM 표시, Benchmark 보기, HTTP 중단 후 재연결 PASS.
- 공식 Jazzy Dashboard 브라우저에서 Map/Robots/Tasks 화면 기동 PASS. 공식 UI의 협동3 live 데이터 표시는 미검증.
- ROS domain 155에서 기존 S01 Fake runner로 robot1, 관제 snapshot, RMF 배정 및 완료 확인 PASS.
- 기존 L2 disjoint runner에서 robot1/2의 실제 Fake 위치 변화와 완료 확인 PASS.
- 격리 container에서 실제 Schedule WS itinerary 및 lane closure 우회 확인 PASS. graph는 L2 실험용이다.
- 기존 L3 concurrent runner에서 두 로봇의 배정, Core queue, 취소/완료 수신 및 Chrome 실제 화면 표시 PASS.
- ROS synthetic test에서 별도 namespace, 중복/지연 이벤트, stale 및 재연결 처리 PASS.

## 미완료 및 해석 제한

정비소 운영 graph의 실측 정합, 실제 교차로 협상·양보, 장비 인터락 및 잠금 producer, 협동3 전체 WorkRequest/장비 흐름, Isaac 실행 및 clock reset 통합 검증은 미완료다. Level 2 교차 시험은 협상 0건 및 Fake 간격 실패로 기록됐다. 이를 성공으로 표현하지 않는다. Lane closure는 계획 보고 상태이며 물리 정지 증거가 아니다. Benchmark 화면은 기존 산출물만 표시했고 새 비교 실험은 하지 않았다. Codex 4 반복 측정과 벽시계상 중첩 여부는 별도 원본 자료가 없어 확인하지 않았다.

초기 Level 3 runner 종료에서 남은 Schedule 및 Dispatcher 자식은 실행 경로 확인 뒤 정리했다. 임시 runner를 직접 실행하도록 수정해 후속 Chrome 검증과 포트 회수를 확인했다. 공식 Web 및 도메인 검증용 임시 컨테이너/프로세스는 종료했다.

## 다음 작업

1. 운영에 사용할 실제 협동3 graph, 좌표, lane index와 map 정합을 검증한다.
2. Claude 담당 adapter/relay에서 관제 요청 ID와 RMF booking ID, task 상태 및 backend를 명시적으로 연결한다.
3. Codex 2 producer가 negotiation participant, yield 이유, closure, zone holder, reroute 근거를 제공할 때만 해당 실제 이벤트를 표시한다.
4. 격리 Isaac 세션에서 초기 localization, TF 및 `/clock` freshness를 확인하고 관측 전용으로 실행한다.
5. 공식 Dashboard가 협동3 Fleet/Task/map을 실제로 받는 별도 연결 시험과 시연용 권한 구성을 확인한다.

## 실행 명령

Fixture 기본 실행 및 종료는 다음과 같다.

```sh
PYTHONDONTWRITEBYTECODE=1 python3 tools/visualization/serve.py
# http://127.0.0.1:8155
# 종료: Ctrl+C
```

실제 협동3 Fake 관측은 Jazzy와 결합 overlay를 source하고 전용 155/LOCALHOST 셸에서 실행한다.

```sh
source /opt/ros/jazzy/setup.bash
source /path/to/existing/combined-install/local_setup.bash
env -u FASTRTPS_DEFAULT_PROFILES_FILE -u FASTDDS_DEFAULT_PROFILES_FILE \
  -u CYCLONEDDS_URI -u ROS_DISCOVERY_SERVER -u ROS_STATIC_PEERS \
  ROS_DOMAIN_ID=155 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  RMW_IMPLEMENTATION=rmw_fastrtps_cpp PYTHONDONTWRITEBYTECODE=1 \
  python3 tools/visualization/serve.py --mode live-fake --backend rmf \
  --fleet repair --control-status \
  --map "$HOME/3rd_project_ws/src/repair_project/repair_navigation/maps/shop.yaml" \
  --locations "$HOME/3rd_project_ws/src/repair_project/repair_common/config/locations.yaml"
```

기본 `/repair_rmf/task_states`와 `/robotN/amcl_pose`가 준비됐는지 확인한다. topic 이름이 다르면 README의 `--task-topic` 및 `--pose-topic`을 사용한다. L3 runner처럼 AMCL 대신 Fake model pose를 관측할 때는 `--rmf-pose`와 해당 fleet/graph를 지정한다. Isaac 실행 준비는 REPORT 및 README의 진단 항목을 먼저 읽고 검증된 Isaac graph와 map을 전달한다.

## Git 마무리

이번 종료 시 시작 HEAD와 원격 `origin/agent/rmf-visualization`은 동일했고, 추적 대상 변경도 없었다. 이 HANDOFF만 별도 `[agent]` 커밋으로 기록한다. push는 사용자가 확인할 때까지 보류한다. 현재 로컬/원격 차이와 정확한 push 명령은 종료 응답에 기재한다.
