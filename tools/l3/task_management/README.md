# Level 3 작업 관리

ROS 2 Jazzy의 RMF Core, EasyFullControl Python 바인딩, 시스템 Python과
`jsonschema`가 필요하다. 예제 waypoint는 CPU fixture 전용이다.

```bash
source /opt/ros/jazzy/setup.bash
cd tools/l3/task_management
/usr/bin/python3 -m unittest -v
/usr/bin/python3 task_client.py service
/usr/bin/python3 task_client.py --fleet l3_fake --robot robot2 --fake-action success service charge_B
```

CPU 검증은 Jazzy가 설치된 전용 컨테이너 또는 격리된 네트워크 네임스페이스
안에서 아래처럼 실행한다. 스크립트가 직접 시작한 프로세스만 종료한다.
Ctrl-C로 중단한다. Docker 실행 시 GPU 장치 전달 없이 `--network none`을 사용한다.

```bash
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=153 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export L3_SOURCE_SHA="$(git rev-parse HEAD)"
bash tools/l3/task_management/verify_fake.sh "/tmp/l3-$(date -u +%Y%m%dT%H%M%S)-$$"
```

스크립트는 실제 RMF Dispatch와 robot2 대상 Compose 및 Fake Custom Action을 요청한다.
개별 실험은 fixture 프로세스가 살아 있는 동안 같은 환경에서 `task_client.py`에
`--send --environment fake`를 추가한다. `--cancel BOOKING_ID`로 취소를 요청한다.
동일 request ID는 상관관계 확인용이며 재전송에 안전한 서버 동작을 보장하지 않는다.

Isaac 연동은 통합 후 전용 도메인에서 실제 graph의 waypoint를 확인하고, 상태 리스너와
MoveTo 결과 기록을 연결한 다음 수행한다. 이 저장소의 fixture 장비는 실장비를 작동시키지 않는다.

이 노트북에서는 설치된 호스트 Jazzy 바이너리를 기존 이미지에 읽기 전용으로
마운트해 검증했다. 로컬 WebSocket에는 Python `websockets.sync.server`가 필요하다.
원본 증거는 새 하위 디렉터리에 저장된다.

```bash
root=$(git rev-parse --show-toplevel)
evidence=$(mktemp -d /tmp/codex3-l3-evidence.XXXXXX)
suite=regression
docker run --rm --name "codex3-l3-153-$$" --network none \
  --user "$(id -u):$(id -g)" -e ROS_HOME=/tmp/ros \
  -e ROS_DOMAIN_ID=153 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  -e L3_SOURCE_SHA="$(git rev-parse HEAD)" \
  -v /usr:/usr:ro -v /opt/ros/jazzy:/opt/ros/jazzy:ro \
  -v "$root/tools/l3/task_management:/l3:ro" -v "$evidence:/evidence" \
  ros:jazzy-ros-base-noble bash -c \
  'source /opt/ros/jazzy/setup.bash && bash /l3/verify_fake.sh /evidence/run "$1"' bash "$suite"
```

`task_client.py --watch BOOKING_ID --environment fake --send`는 fixture relay의 최근
상태를 관측한다. 캐시 범위 밖의 booking과 여러 fleet의 영구 이력 조회는 지원하지 않는다.

## 2차 CPU 시나리오

기존 Docker 명령의 `suite=regression` 값을 원하는 시나리오로 바꾼다. suite마다 새 증거
디렉터리와 별도 컨테이너를 사용한다.

```bash
# ROS_DOMAIN_ID=153 및 LOCALHOST는 기존 컨테이너와 같은 설정
bash /l3/verify_fake.sh /evidence/run-concurrent concurrent
```

`concurrent`, `fault`, `offline`, `stale`, `cost_robot1`, `timeout`, `duplicate`,
`regression`을 지원한다. `duplicate`는 Core의 재수락 재현 케이스로,
동일 booking의 Core 시작이 두 번 관측되면 실패한다.

## 영속 제출 및 복구

같은 RMF 배포에 대해 모든 제출 프로세스가 동일 SQLite 파일 및 scope를 사용한다.
새 업무는 새 application request ID로 제출한다. 명령에 동일한 ID와 payload를
다시 전달하면 작업을 재발행하지 않고 저장된 결과를 반환하거나 기존 booking을 관측한다.
동일 ID의 다른 payload 또는 scope는 거절한다. DB는 컨테이너 수명보다 오래 유지되는
로컬 볼륨에 두고 Git에 저장하지 않는다.

```bash
python3 task_client.py --environment fake --send \
  --ledger /evidence/requests.sqlite --ledger-scope codex3-fake-153 \
  --request-id work-001 --fleet l3_fake --robot robot1 service
```

응답을 잃었다면 같은 명령에 `--reconcile`을 붙여 상태 릴레이만 조회한다.
실험 relay는 최근 100개 메시지를 보관하므로 오래된 작업이나 relay 재시작 이후에는
확인 가능한 증거가 없을 수 있다. 라벨 일치 후보가 없거나 여럿이면 불확실 상태를
유지한다. 완료·실패·취소를 포함한 기존 업무의 의도적 재실행에는 새 ID를 발행한다.
`--ledger` 없이 실행하는 명령은 원래의 raw client 경로다.
3차 회귀를 재현하려면 위 Docker 명령의 `suite=recovery`를 지정한다.

CLI가 실행 중이거나 같은 요청을 다시 조회할 때만 원장이 Core 상태로 갱신된다.
상태 릴레이가 없는 배포의 경우 이미 기록된 booking은 보존되며 새 실행을 발행하지 않는다.
