# 협동3 연결

Fleet은 하나로 유지하고 로봇별로 콜백 큐, ActionClient, freshness와 motion 상태를 소유한다. `adapter.py`는 repair_rmf `564c440`의 FakeFleet 동작을 import하며 협동3 MoveTo와 Fake 서버를 그대로 사용한다. 본체에 반영할 때는 로봇 상태 기계와 Fleet 수명주기를 분리해 실험 코드의 상속 초기화 우회를 제거한다.

관제에는 로봇·작업·Activity·Action UUID와 함께 대기 원인 및 근거 이벤트 ID를 전달한다. 협상에 따른 대기 증거가 확보될 때만 `YIELDING=9`를 발행한다. 작업 대기, 장비 잠금, stale, offline, 비상정지는 별도 원인으로 유지한다.

PR #19의 목적지 예약과 경로 구역 권한은 실제 정지와 종결 확인까지 유지한다. PR #28의 기본 FSM 및 RMF 요청 전 예약 조건을 보존한다. lane close/open은 계획 입력으로 취급한다. 자원 승인에는 별도로 fresh pose, footprint, 진행 중 경로 권한, 기존 장비 holder 및 실제 정지가 필요하다. 구역 잠금이 중첩되면 마지막 holder가 해제될 때만 lane을 연다.
