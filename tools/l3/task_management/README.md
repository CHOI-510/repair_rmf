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
