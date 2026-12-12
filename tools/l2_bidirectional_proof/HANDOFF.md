# HANDOFF (`agent/l2-bidirectional-proof`)

## 요약

`tools/l2_bidirectional_proof/`에서 Open-RMF Jazzy 2.7.2 `EasyFullControl` + `rmf_traffic_schedule` 기반 **양방향 병목 교통 협상 정상 통과(3/3 PASS)**를 CPU/Fake 환경(`ROS_DOMAIN_ID=157`, `--network none`)에서 입증했습니다.

## 핵심 확인 사항

1. 양쪽 로봇 모두 `compose`(`go_to_place`) 실태스크로 등록하고 출구/대기 포인트를 분리(`r1_start ≠ r2_goal`, `r2_start ≠ r1_goal`) + 교차/대피(`siding`) 구조를 제공하면, itinerary 강제 주입 없이도 `NegotiationNotice` → `NegotiationProposal` → `NegotiationAck` → `NegotiationConclusion(resolved=True)` → 양쪽 `itinerary_set` 갱신 → 양쪽 Fake 주행 완료까지 일관되게 통과합니다.
2. 기존 `tools/l2/`의 교차로/병목 실패는 ① 순차 투입 시 `FindPath`의 `ScheduleRouteValidator`가 사전 의존성으로 해결해 `NegotiationNotice`가 발생하지 않았던 점, ② 대피/출구 분리 없는 동일 종점 점유 구조, ③ QoS/Fake 추종 방식 차이에서 비롯된 것으로 해석됩니다.

## 재현 명령

```bash
./tools/l2_bidirectional_proof/run_proof.sh 3 /tmp/l2_bidir_out
```

- 본 브랜치는 `tools/l2_bidirectional_proof/` 내부만 추가했으며, `tools/l2/`, `tools/negotiation_repro/`, 본체 및 타 에이전트 worktree는 수정하지 않았습니다.
