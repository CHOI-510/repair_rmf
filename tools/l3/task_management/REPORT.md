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

## 2차 CPU 검증 · 2026-12-12

부모 커밋 `0fa3f88ac57cfc36bcd720e28eccdb56b4718146`에서 시작했다.
Jazzy RMF Core 2.7.2와 Fake 로봇 2대를 기존 컨테이너 이미지의
`--network none` 및 ROS domain 153에 격리했다.
Task Client JSON과 이벤트 v1은 1차 결과와 동일하다.

| 항목 | 결과 | 관측 근거 |
| --- | --- | --- |
| busy 로봇과 신규 자동 배정 | PASS | robot1 이동 도중 요청을 보내 robot2가 배정·완료 |
| 연속 요청 및 대기열 | PASS | robot1 두 번째 Direct 요청이 Core에서 queued, 이전 이동의 Fake 정지 확인 후 시작, completed |
| 이동 실패 | PASS | robot1 이동 실패 후 예약된 후속 이동 미실행, Core canceled, 다음 자동 요청은 robot2에 배정·완료 |
| 외부 취소 및 Fake 정지 | PASS | Cancel API 수락, 기존 booking canceled, fixture에서 기존 이동 제거 및 완료 없음, 다음 이동 시작 |
| offline·stale 배정 | PASS | 시작부터 offline인 robot1과 온라인 등록 후 모의 pose dropout을 주입한 robot1을 각각 commission에서 제외. 두 실험 모두 robot2 배정·완료 |
| 중복 Direct 요청 | FAIL | 완료 후 동일 request ID를 재전송했을 때 Core에서 같은 booking을 두 번 시작. 서비스 위치에 있던 두 번째 실행에서 추가 이동은 없었음 |
| 지연된 이전 이동 결과 | PASS (fixture 주입) | 다음 이동이 시작된 뒤 이전 실행의 완료 콜백 경로에 신호 주입. execution ID 불일치로 폐기, pose 유지, 다음 booking 완료 |
| Custom Action·장비 timeout | PASS | 로컬 장비 deadline 약 1초 후 실패 원인 기록 및 Core canceled. 복귀 activity 시작 없음 |
| 후보 로봇별 비용 | PARTIAL | 각각 혼자 commission 시 같은 service 요청의 fleet 제안 비용 robot1 4.750031, robot2 8.500053. 같은 경매의 탈락 후보 점수와 비용 단위는 N/A |
| 자동 배정·Compose 회귀 | PASS | 두 로봇 idle 자동 배정, robot2 Compose 및 장비 성공, 장비 실패 시 취소·후속 차단 |

### 반복 실험과 해석

- Docker `--init`을 사용한 초기 실행 6건은 호스트 바이너리 마운트와
  `docker-init` 경로가 충돌해 종료 코드 127이었다. 기존 환경과 같이 `--init` 없이 다시 실행했다.
- `wave2-20261212T121410-concurrent`는 busy 배정·외부 취소·Fake 정지를 관측했지만,
  후속 이동의 10초 fixture 시간이 RMF 재계획 주기와 겹쳐 계속 교체됐다.
  재실행 `wave2-20261212T121638-concurrent`에서는 busy 이동을 9초,
  다음 이동을 5초로 조정했다. 이전 실행이 정지한 뒤 약 0.050 s에 다음 이동을 시작했고,
  이전 완료 주입은 다음 이동 시작 약 1.849 s 후에 폐기됐다.
- 두 로봇이 동시에 참여한 busy 경매에서 Fleet Adapter가 robot2를 새 비용
  0.000381로 제안했다. 단일 fleet의 입찰 값과 선택 결과를 관측했다.
  별도 로봇 단독 비교 값은 두 로봇을 함께 평가한 경매의 후보별 점수로 환산할 수 없다.
- Fake 로봇은 승인된 이동 완료에서만 pose를 갱신한다. 정지 확인은 Fake 활성
  이동 제거와 정지 후 늦은 완료 입력 폐기를 검증했다. 실제 속도·제동·ROS 연결의
  동적 상실 및 장비 인터락은 NOT TESTED다.
- 완료된 요청의 재시도는 실패를 재현했다. 활성 요청 재전송, Dispatcher 중복,
  실제 어댑터/관제의 영속화와 재시작은 NOT TESTED다.

### 증거와 재현

`evidence/wave2_metadata.json`은 모든 실행 ID와 종료 코드, source snapshot
위치를 담는다. `evidence/wave2_measurements.csv`의 timestamp는 UNIX wall 초다.
Fixture tick은 50 ms이며 시뮬레이션 시각과 물리값은 N/A다. bidding 로그는
`evidence/wave2_bids.csv`에 추출했다. 원본 로그·설정 스냅샷·diff는 실행
노트북의 metadata 경로에서 확인할 수 있다. 스크린샷은 N/A다.

README의 기존 Docker 명령 마지막에 suite 이름을 추가한다. 각 suite는 새 증거
디렉터리에서 실행한다. `duplicate`는 현재 버전에서 재현 시 실패가 기대된다.

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=153 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
bash /l3/verify_fake.sh /evidence/run-concurrent concurrent
```
