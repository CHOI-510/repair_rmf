# L1 본체 연동 인계

| 저장소와 코드 | 재현 및 관측 | 변경 계약과 성공 조건 |
|---|---|---|
| repair_rmf `repair_rmf/tf_pose.py`의 `attach`, `TfPose.on_clock`, `stale_reason`; `adapter.py`의 `FakeFleet.tick` | Fake fixture에서 odom만 중단하면 TF fresh가 유지된다. 동일 clock stamp를 반복해도 수신 자체는 계속된다 | odom stamp/수신 시간과 clock 값의 전진을 따로 제공. reset epoch 변경 시 오래된 측위·TF·odom 폐기. 독립 스트림 손실이나 pause/reset 중 신규 요청 거절을 실제 RMF로 확인 |
| repair_rmf `repair_rmf/adapter.py`의 `FakeFleet.navigate`, `on_goal`, `on_result`, `stop_motion` | 실패 후 신규 task/UUID는 구별됨. 이전 결과 무시는 단위 PASS. cancel 타임아웃·응답 유실은 재현 필요 | robot, task ID, activity ID, goal UUID, 소유권 epoch를 연결한 상태 제공. 별개 요청에 늦은 결과가 반영되지 않고 정지 확정 전 이동 슬롯이 유지되어야 함 |
| 협동3 `repair_control/repair_control/rmf_backend.py`의 `RmfIo.response`, `RmfBackend._drive`, `_confirm_stop`, `_still` | AMCL/TF pose 근거에 odom 속도와 freshness를 결합할 필요가 있음. 기존 단위에서 미확인 정지 시 예약 유지 PASS | 응답 유실 시 요청 ID와 소유권 유지. 동일 task·goal 종결 및 fresh TF/odom 정지 구간이 확인돼야 예약 해제 가능 |
| 협동3 `repair_control/repair_control/control_node.py`와 위 `RmfBackend` 초기화 | 관제/RMF를 활성 task 도중 재시작하는 E2E 필요 | 신규 intake 전에 task/goal/예약을 읽고 대조. 상태 미확정이면 격리하고 자동 재발행 금지 |

재현된 케이스는 [HANDOFF](HANDOFF.md)의 도메인 151 명령을 실행한다. 기존 관제 단위는
`python3 -m pytest -q tests/test_motion.py <협동3>/repair_control/test/test_rmf_backend.py`로 실행한다.
Jazzy 및 RMF overlay와 협동3 Python 경로를 준비한다.

PoC 3 명령을 연결할 때는 현재 `tests/poc1_e2e.py`의 RMF ApiRequest/ApiResponse에 맞춘다.
명령 소유권 및 예약을 확보한 관제 경로와 상태 조회 인터페이스가 필요하다.
실제 graph, fleet 구성과 waypoint 좌표를 고정한 다음 activity/goal 결과를 대조한다.
정지 판단에는 동일 goal terminal, 후속 goal 부재, fresh TF 변위와 fresh odom 속도를 사용한다.
