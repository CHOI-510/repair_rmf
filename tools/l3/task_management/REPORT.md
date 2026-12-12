# Level 3 CPU 검증 · 2026-12-12

원격 기준은 repair_rmf `564c44079486e7fce3ea0822ba70bdafc59d9628`,
협동3 `feat-26-rmf-level1` `aadd520012ce6c6515374e33e7d54c4603d1cc24`이다.
ROS Jazzy의 rmf_task_ros2 및 rmf_fleet_adapter 2.7.2, rmf_api_msgs 0.3.1을 사용했다.
설치된 API 스키마로 Dispatch, Direct, Cancel 요청 외피를 검증했다.
Compose의 `go_to_place` 및 `perform_action`은 설치된 Core에서 직접 실행했다.

| 실행 | 결과 | RMF 관측 |
| --- | --- | --- |
| 스키마 단위 테스트 | PASS 3/3 | 설치 헤더 기반, 네트워크·Mock 없음 |
| run-001 | FAIL | Dispatcher 입찰 0건, Compose 허용 콜백 등록 전 |
| run-002 | PARTIAL | 입찰·배정·Fake 이동 및 동작 실행, 클라이언트 종료 상태 관측 timeout |
| run-003 | PASS | 로컬 WebSocket 상태 수집 추가 후 Dispatch 및 Direct Compose 완료 |
| run-004 | PASS | Dispatch 및 Compose 완료, Fake 장비 실패 시 RMF canceled 및 후속 이동 차단 |

run-004의 Core 플래너는 로봇 2대와 요청 1건을 계획했고 Fleet Adapter는 robot1에 대해
새 비용 4.750067을 보고했다. Dispatcher는 fleet 입찰 1건을 받았고 robot1 예상 배정을
기록했다. 후보별 비용과 비용 모델의 단위는 N/A다. 시작 위치는 실험 graph의 서비스
지점에서 3 m 및 6 m 떨어져 있다. 단일 fleet 입찰 결과로 최적성과 다중 fleet 순위를
판정할 수 없다.

성공 Compose의 robot2 활동 3개는 이동, Fake 장비, 복귀 순으로 완료됐다.
각 wall-clock 구간은 약 1.05 s이고 fixture 타이머 간격은 50 ms다.
실패 시 Fake 장비 작업 1회가 실패하고 내부 API로 취소가 수락됐으며 RMF 상태가
canceled로 전이했다. 실제 정지와 물리 시간은 N/A다.
run-004 스크립트 종료 코드는 0이며 SIGTERM 정리 시 fixture가
`ExternalShutdownException`을 로그에 남겼다.

NOT TESTED — busy/연속 자동 배정, 이동 실패, 외부 API 취소 및 중간 정지 확인,
offline/stale 배정, 중복 요청 재시도, 늦은 활동 결과, 별도 장비 timeout 및 장비 실연동.
Fixture에서 상태 역행 필터와 활동 중복 방지 로직은 구현했지만 해당 장애 주입은 하지 않았다.
외부 cancel 명령의 실제 응답 및 릴리스는 별도 검증이 필요하다.
서버 이력 조회는 fixture relay의 최근 상태 관측 범위만 제공한다.

## 재현과 증거

README의 CPU Docker 명령과 `verify_fake.sh`를 사용한다.
`evidence/metadata.json`과 `evidence/measurements.csv`는 검토한 요약이다.
timestamp는 UNIX wall second다. 서로 다른 요청은 booking ID로 결합한다.
원본을 읽으려면 실행 노트북에서 metadata의 경로를 연다. 임시 로컬 저장소이며 기기 간
접근은 제공되지 않는다. 초반 실행의 전체 설정 diff 및 정확한 프로세스 시작·종료 시각은
NOT RECOVERABLE이다. 기록의 시간 범위는 첫·마지막 ROS 로그다. 최종 재현 설정은
`config/`에 있다. 그래프와 스크린샷은 미측정이다.

## 12월 16일 Isaac 검증

Claude 통합 후 robot1 MoveTo, pose, 실제 graph, 상태 릴레이를 격리된 Isaac
도메인 153으로 올린다. 현재 PoC 2 스크립트는 도메인 141 전용이며 이 단계에 재사용할
도메인 인자와 통합 launch가 아직 없다. 아래는 통합 스택에서 실행할 명령이다.
환경 변수는 검토한 Isaac fleet과 graph에서 확인한 이름으로 설정한다.

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=153 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
: "${ISAAC_RMF_FLEET:?validated Isaac fleet name required}"
: "${ISAAC_RMF_WAYPOINT:?validated Isaac graph waypoint required}"
ros2 node list --no-daemon
ros2 topic info /l3_task_state_updates --verbose
python3 tools/l3/task_management/task_client.py --environment isaac --send \
  --timeout 90 --scenario isaac_robot1_direct --fleet "$ISAAC_RMF_FLEET" \
  --robot robot1 "$ISAAC_RMF_WAYPOINT"
```

직접 이동의 MoveTo goal UUID, 최종 pose 및 정지를 확인한 후 같은 waypoint를
robot 옵션 없이 Dispatcher에 보내 자동 배정을 비교한다. 장비 인터락은
[통합 계약](INTEGRATION.md)에 따라 별도 검증한다.
