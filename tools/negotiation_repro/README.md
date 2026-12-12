# Traffic Negotiation 최소 재현 (`tools/negotiation_repro`)

Open-RMF Jazzy (`rmf_fleet_adapter` / `rmf_traffic_ros2` `2.7.2`, `rmf_traffic` `3.3.3`) 환경에서 **실제 `rmf_traffic_schedule` 기반 Traffic Negotiation(`NegotiationNotice` → `NegotiationProposal` → `NegotiationConclusion`)** 을 독립적으로 최소 재현하는 도구입니다.

> **범위 분리**: 이 디렉터리는 협동3 Fleet Adapter 통합이나 `tools/l2/` 검증과 무관한 **순수 RMF Traffic Negotiation 최소 재현** 전용입니다.

## 구성 파일

- `config/graph.yaml`: 중앙 교차로(`west_wait` ↔ `crossing` ↔ `east_wait`)와 북측 우회 경로(`north_west` ↔ `north_east`)가 포함된 5-vertex 그래프
- `config/fleet.yaml`: `robot1`, `robot2` 최소 `EasyFullControl` 설정 (`footprint: 0.67`, `vicinity: 0.87`)
- `repro.py`:
  1. `EasyFullControl`로 `robot1`(id 0), `robot2`(id 1) 두 Schedule participant 등록
  2. `robot2`에 `compose` (`go_to_place` → `east_wait`) 직접 요청 제출
  3. `robot2`의 `ItinerarySet` 생성 직후, `robot1`의 `Participant.set_itinerary()`로 동일 시간대 반대 방향 충돌 궤적 주입
  4. `NegotiationNotice`, `NegotiationProposal`, `NegotiationRejection`, `NegotiationForfeit`, `NegotiationAck`, `NegotiationConclusion`, `NegotiationStates`, `NegotiationStatuses`, `ItinerarySet` 및 토픽 QoS 기록
- `run_repro.sh`: `repair-rmf:jazzy` CPU Docker 컨테이너(`--network none`, `ROS_DOMAIN_ID=157`, `LOCALHOST`)에서 `rmf_traffic_schedule`과 `repro.py` 실행

## 실행 방법

```bash
./tools/negotiation_repro/run_repro.sh /tmp/negotiation_repro_out
```

실행 결과 요약은 표준 출력으로, 상세 JSON 증거는 `/tmp/negotiation_repro_out/repro_evidence.json`에 저장됩니다.
