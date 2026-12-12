# HANDOFF (`agent/negotiation-repro`)

## 완료된 내용

- `tools/negotiation_repro/`에 Open-RMF Jazzy 2.7.2 기반 Traffic Negotiation 최소 재현기 구현 및 CPU Docker(`ROS_DOMAIN_ID=157`, `--network none`) 검증 완료.
- 2개 Schedule participant(`robot1`, `robot2`) 간 시간 충돌 itinerary에 대해 `NegotiationNotice(1)` → `NegotiationProposal(4)` → `NegotiationRejection(1)` → `NegotiationAck(1)` → `NegotiationConclusion(1, resolved=True)` 및 `robot2` 우회 재계획(`plan=1004, ver=1`)을 실측 확인.
- 실제 퍼블리셔 QoS 확인:
  - `negotiation_notice` / `negotiation_proposal` / `negotiation_conclusion`: `RELIABLE + VOLATILE`
  - `negotiation_states` / `negotiation_statuses` / `itinerary_set`: `RELIABLE + TRANSIENT_LOCAL`

## Codex 2 / 후속 통합 전달 사항

1. `tools/l2/verify.py`에서 `negotiation_notice` / `negotiation_conclusion`을 `qos_profile_sensor_data`(BestEffort) 대신 `RELIABLE + VOLATILE`로 구독하고, 필요 시 `negotiation_states` / `negotiation_statuses`(`RELIABLE + TRANSIENT_LOCAL`)도 함께 수집하는 것을 권장합니다.
2. 순차 태스크 투입은 `FindPath`의 `ScheduleRouteValidator`가 사전 회피 + `WaitForTraffic` 의존성으로 해결하므로 `NegotiationNotice`가 발생하지 않는 것이 정상입니다. `tools/l2/`에서 사후 협상까지 검증하려면 **동시 투입** 또는 **선행 로봇 지연 주입** 시나리오를 분리 구성해야 합니다.
3. 본 브랜치는 `tools/negotiation_repro/` 외부 파일을 수정하지 않았습니다.
