# Open-RMF L2 양방향 교통 협상 정상 통과 증명 보고서

## 1. 기준 코드 및 실행 환경

- 기준 브랜치 SHA:
  - `origin/agent/l2-traffic`: `1093abd04d063ea9f085e1fb5858becbf64a6c56`
  - `origin/agent/negotiation-repro`: `7a7fe740e88703ad33263adf2d5d6eb0905f9a49`
- 전용 브랜치 / 디렉터리: `agent/l2-bidirectional-proof` / `tools/l2_bidirectional_proof/`
- 컨테이너: `repair-rmf:jazzy` (`9b04c567fa22`, CPU 전용, `--network none`)
- ROS 환경: `ROS_DOMAIN_ID=157`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, `RMW_IMPLEMENTATION=rmw_fastrtps_cpp`, wall time (Isaac Sim / GPU 미사용)

## 2. 시나리오 및 금지 사항 준수

- `config/graph.yaml`:
  - `robot1`: `r1_start (-6.0, -2.0)` → `west_entry (-3.0, 0.0)` ↔ `bottleneck_mid (0.0, 0.0)` ↔ `east_entry (3.0, 0.0)` → `r1_goal (6.0, 2.0)`
  - `robot2`: `r2_start (6.0, -2.0)` → `east_entry (3.0, 0.0)` ↔ `bottleneck_mid (0.0, 0.0)` ↔ `west_entry (-3.0, 0.0)` → `r2_goal (-6.0, 2.0)`
  - 대안 우회: `west_entry (-3.0, 0.0)` ↔ `siding (0.0, 2.8)` ↔ `east_entry (3.0, 0.0)`
- 두 로봇 모두 `EasyFullControl` (`submit_direct_request`, `compose` `go_to_place`)로 실제 태스크를 수락하며 **itinerary 강제 주입 없이** 동시 계획 충돌로 실제 `rmf_traffic_schedule` 협상을 유발했습니다.
- Fake 이동 모델은 `fleet.yaml` 속도(`0.8 m/s`)로 연속 보간 이동하며, RMF `stop()` 수신 시 즉시 중단하고, 목표 도달 후에만 `execution.finished()`를 호출합니다.

## 3. 3회 반복 실측 결과 (`evidence/results.csv`)

| Trial | Verdict | Notice | Proposal | Ack | Conclusion (`resolved`) | R1/R2 Itinerary | R1 도착(s) | R2 도착(s) | 최소 거리(m) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **PASS** | 1 | 4 | 1 (`both_acked=True`) | 1 (`True`) | 2 / 2 | 27.9327 | 23.9801 | 2.2002 |
| 2 | **PASS** | 1 | 4 | 1 (`both_acked=True`) | 1 (`True`) | 2 / 2 | 28.0225 | 24.0545 | 2.2002 |
| 3 | **PASS** | 1 | 4 | 1 (`both_acked=True`) | 1 (`True`) | 2 / 2 | 27.9404 | 23.9887 | 2.2002 |

- **최소 안전 거리**: 전 회차 `2.2002 m >= 1.34 m` (`2 × footprint 0.67 m`) 확보.
- **협상 소요 시간**: `0.1511 ~ 0.1513 s`.
- **실제 양쪽 itinerary 갱신 및 경로 분리 (`evidence/trial_1.json`)**:
  - 초기(`ver=0`): `robot1`(`p=0`), `robot2`(`p=1`) 모두 `bottleneck_mid [0.0, 0.0]` 통과 계획 → 충돌.
  - 협상 후(`ver=1`): `robot2`(`plan=1001, ver=1`)는 `bottleneck_mid [0.0, 0.0]` 직진 통과, `robot1`(`plan=1002, ver=1`)는 `robot2`에 대한 `dependencies`와 함께 `siding [0.0, 2.8]` 우회 경로로 갱신되어 두 로봇 모두 목적지 도달 및 RMF 태스크 완료(`r1_rmf_done_s`, `r2_rmf_done_s`) 확인.

## 4. PASS 판정 근거

1. 실제 `NegotiationNotice` 수신: **3/3 PASS**
2. `NegotiationConclusion(resolved=True)`: **3/3 PASS**
3. 양쪽 participant(`0`, `1`) 정상 `NegotiationAck(updating=True)`: **3/3 PASS**
4. 양쪽 `itinerary_set` 갱신(`ver=0 → ver=1`): **3/3 PASS**
5. 두 로봇 Fake 주행 및 RMF 태스크 완료: **3/3 PASS**
6. 최소 안전 거리(`2.2002 m >= 1.34 m`) 확보: **3/3 PASS**
7. 3회 반복 실험 전 회차 동일 재현: **3/3 PASS**

> 종합 판정: **PASS** (`tools/l2_bidirectional_proof/evidence/results.csv`, `trial_1.json`~`trial_3.json`).
