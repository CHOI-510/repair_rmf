# L1 검증 도구

저장소 루트에서 실행한다. ROS Fake 회귀는 DDS discovery OFF로 같은 프로세스 안에서 검사한다.
Isaac 관측은 독립 도메인 141과 LOCALHOST에서 실행한다.

```bash
source /opt/ros/jazzy/setup.bash
tools/l1_validation/verify_l1.sh cpu
tools/l1_validation/verify_l1.sh ros-tf
source scripts/env_poc.sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD:${PYTHONPATH:-}"
python3 tools/l1_validation/verify_poc3.py observe --seconds 30 > /tmp/poc3-robot1.jsonl
python3 tools/l1_validation/verify_poc3.py report --trace /tmp/poc3-robot1.jsonl
```

관측 trace는 시뮬레이션 시계, monotonic 시간, TF stamp/age, 측위,
odom 시각, stale 전환을 기록한다. 순간 tf_stale 원인은 미확정이다.
`preflight`는 동일한 표본을 출력하며 미완료 게이트를 종료 코드 1로 표시한다.
현재 `move`와 `cancel`은 차단 상태다. 설치된 RMF 버전 및 검증된 Isaac graph가 확보되면
`tests/poc1_e2e.py`의 ApiRequest/ApiResponse와 상태 수집기 계약을 대조해 구현한다.

## 전환 절차

신규 요청을 막고 기존 요청을 취소한다. 동일 task 및 MoveTo goal 종결, 신규 goal 부재,
fresh TF와 odom으로 정지 상태를 확인한다. 예약과 장비 인터락 상태를 대조하고
권한 해제 조건이 충족된 경우에만 해제를 확인한다. RMF와 관제를 종료하고
관제를 `move_backend:=fsm`으로 다시 시작한다. 상태가 불명확하면 격리를 유지한다.
시뮬레이션 시계 reset 후 기존 세션 기록에 따라 Nav2 재시작과 재측위를 거친다.

## 본체 담당 확인 항목

- `repair_rmf/tf_pose.py::attach`는 odom을 직접 검사하지 않는다. TF를 계속 발행하면서
  filtered odom만 중단하는 실험으로 누락을 분리하고 odom freshness를 별도 근거로 사용한다.
- `repair_rmf/tf_pose.py::TfPose.on_clock`은 동일 시각 수신도 clock 수신 시각으로 기록한다.
  동일 stamp를 반복 발행하는 pause를 별도 재현하고 시계 값 전진과 메시지 수신을 구분한다.
- `repair_rmf/adapter.py::FakeFleet.on_result`는 stopping에서 결과 수신 시 슬롯을 비운다.
  결과 직후 odom/TF가 여전히 이동하는 Fake 사례를 재현해 정지 확인 및 관제 예약 상태를 검증한다.
- `FakeFleet.navigate/on_result`의 task/UUID 로그와 RMF 상태 이벤트에 활동 식별 및
  terminal 증거를 연결한다. 실제 이동 전에 실측 graph, fleet 정합, Nav2 오차,
  adapter wall-time 및 goal timeout 설정을 확인한다.

## 안정판 PoC 3 도구와 함께 사용

`3a42bcb`의 `scripts/poc3.py`가 preflight 및 실제 이동·취소의 읽기 전용
판정기다. `verify_poc3.py observe/report`는 clock reset, TF stamp/age,
odom 중단과 stale 전환을 JSONL로 저장하는 보조 진단이다.
보조 preflight는 센서 및 서비스 발견을 출력하고 종료 코드 1을 반환한다.
어느 도구도 이동을 발행하지 않는다. `prepare_graph.py`는 실제 map 이미지,
두 실측 좌표, 경로 검토를 받은 뒤에만 graph를 생성한다.
실행 순서는 [GPU_CHECKLIST](GPU_CHECKLIST.md)의 최종 고정 기준 절을 따른다.
