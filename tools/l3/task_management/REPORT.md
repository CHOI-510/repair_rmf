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

## 3차 CPU 검증 · 영속 요청과 복구

부모 커밋은 `3cada25584e95b7c75731daa7ec9f1825a92dab1`이다.
Jazzy RMF Core 2.7.2, rmf_api_msgs 0.3.1, 동일 Fake 로봇 2대를 도메인 153,
Docker `--network none`에서 실행했다. SQLite는 같은 로컬 볼륨에 두고, 동일
업무를 각기 독립된 CLI 프로세스에서 제출·재시도했다. Core 자체 재시작은 하지 않았다.

### 확인한 범위

- SQLite 트랜잭션의 단일 claim이 공유 원장의 동일 application 키에 대해
  최대 한 번의 publish 시도를 허용한다. RMF 수락·실행 자체까지 포함한
  exactly-once 보장은 제공하지 않는다. claim 뒤 실제 publish 직전에 종료되면
  업무가 시작되지 않은 상태에서도 원장이 재전송을 보류할 수 있다.
- raw 경로에서 재현한 RMF의 동일 Direct ID 재수락은 2차 FAIL 그대로다.
  원장을 거친 완료·실행 중 재요청과 동시 요청에서는 Core 시작 횟수 1회를 확인했다.
  payload 또는 Direct/Dispatcher 종류가 바뀌면 같은 application 키를 거절한다.
- 요청 종류와 scope가 같은 재조회는 최초 booking을 반환한다.
  실패한 Fake 장비 동작 및 외부 취소는 RMF `canceled`로 보존됐고, 같은 키의
  재요청에 새 작업을 발행하지 않았다. RMF `failed` 및 API `rejected` 종결의
  고정 동작은 SQLite 단위 테스트로 검증했다.
- 이전 booking의 결과와 종결 후 늦은 상태는 원장에서 단위 테스트했다.
  늦은 Fake 이동 결과 폐기를 확인하는 기존 실제 Core 회귀도 PASS였다.
- 설치된 `GetDispatchStates` 스키마는 task ID로 조회하며 원래 ROS 요청 ID를
  제공하지 않는다. `task_discovery_request`는 실행 이력 조회가 아니다.
  응답을 놓친 경우 증거가 있는 예약에 한해서만 읽기 전용 복구한다.

### 최종 실험

`wave3-20261212T125509-recovery`는 **PASS**였다. 32개 하위 실행을 실제 Core에
대해 수행했고 Docker suite는 79초 wall time, 종료 코드 0이었다.
표의 시작 횟수는 해당 booking에 대한 Fleet Adapter 로그 집계다.

| 구간 | 판정 | 관측 |
| --- | --- | --- |
| A · 등록 전 / B · 등록 후 claim 전 | PASS | 재시작 후 최초 전송, 각 Core 시작 1회 |
| C · publish 직후 종료 | PASS · 안전 보류 | 기본 재시도 및 읽기 전용 조회 후에도 상관 booking 증거 없음. Core 시작 0회, 새 publish 없음 |
| D · RMF 수락 / booking 저장 전 | PASS · 조건부 복구 | 기본 재시도는 보류. 명시적 조회에서 유일한 상태 라벨로 `compose.dispatch-0` 복구, Core 시작 1회 |
| E · booking 저장 / 응답 전 | PASS | 저장 booking 재조회, 기존 Core 시작 1회 |
| F · 종결 상태 저장 전후 / G · 재시작 | PASS | 종결 전의 booking은 관측으로, 이미 종결된 booking은 캐시로 복구, Core 시작 각 1회 |
| 실제 Core 응답 폐기 주입 | PASS | Direct 작업은 한 번 실행됐다. 읽기 전용 조회가 wire UUID·라벨·fleet/robot을 대조해 최초 booking을 복구 |
| 실행 중/동시 재요청과 충돌 | PASS | 동시 프로세스 2개 중 publish 1회, Core 시작 1회. payload·요청 종류 변경 거절 |
| 취소·장비 timeout 뒤 재시도 | PASS | 두 건 모두 기존 canceled booking 반환, 추가 실행 없음 |

설치 스키마와 원장 단위 테스트는 6/6 PASS였다.
`wave3-20261212T124816-concurrent`에서 busy 배정, 큐, 외부 취소 및 늦은 Fake
결과 처리가 PASS였고 `wave3-20261212T125115-regression`에서 자동 배정·Direct
Compose·Custom Action 성공 및 실패가 PASS였다. 나머지 2차 결과는 해당 기록을 유지한다.

### 비교 및 한계

첫 recovery 실행은 응답 상관 ID 처리 오류로 timeout을 기록했다. CLI에서 원장
wire ID로 응답을 조회하도록 수정했다. 이후 `wave3-20261212T124854-recovery`는
C/D의 불확실 보류를 포함한 A–G 매트릭스를 통과했다. 추가 실행에서 C에 외부
수신을 요구하던 단정을 제거했다. publish 호출 뒤 프로세스를 잃으면 DDS 아래쪽에서
전달되지 않을 수 있으며, 수신이 관측되지 않아도 자동 재전송하지 않는다.
Dispatcher 라벨을 충분히 대조하지 못한 실행도 원본 로그와 함께 남겼다.

후보별 비용 범위는 2차와 동일한 PARTIAL이다. 별도 단독 입찰은 한 경매의 후보별
비용이 아니다. 운영 DB 통합, 전체 Dispatcher·Fleet·relay 재시작, 영구 상태 이력,
장비 물리 정지와 실제 장비 및 Isaac 검증은 NOT TESTED다. 시각은 UNIX wall 초이며
속도나 물리값은 N/A다.

### 재현과 증거

README의 기존 Docker 명령에서 `suite=recovery`를 지정한다.
회귀는 `suite=regression` 및 `suite=concurrent`로 실행한다.
`evidence/wave3_metadata.json`, `wave3_cases.csv`, `wave3_measurements.csv`에
실행·장애 주입·원장 단계와 Core 시작 횟수를 기록했다. 원본 stdout/stderr,
SQLite DB, 검토한 소스 스냅샷과 diff는 metadata의 실행 노트북 로컬 경로에 있다.
공유 아티팩트는 요약만 포함한다.
