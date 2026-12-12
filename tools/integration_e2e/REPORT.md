# 협동3 RMF 통합 QA 결과

기준 계약은 repair_rmf `aa9d042`의 `docs/INTEGRATION_PLAN.md`다. 아래 시험은 기존 `repair-rmf:jazzy` 이미지, Docker network none, ROS domain 156, LOCALHOST, CPU/Fake에서 실행했다.

| 검증 기준 | 협동3 | repair_rmf |
|---|---|---|
| L1 안정 | `5a536899443a129df97344d06e6197abee050447` | `3a42bcb1bfff41bf010a858bbf95ed783ca17262` |
| C2 중간 확인 | `137681263556f94954e65cf6473f5a6151c2fe54` | `408d2525c00226dee785f9b254833f266b870058` |
| C2/C3 인계 | `cb37ff4046560c6982cda1f3d760f0499d5edb0d` | `0e20cfd9ffe8c2b43773f0def47659adc2b56fc9` |

| ID | L1 관측 |
|---|---|
| D1 | PASS. 협동3 단위 122개, T001 SUCCESS와 충전소 이외 로봇 예약 해제 |
| D2 | PASS. FSM/RMF 8개 확인, MoveTo 송신자는 각각 관제와 RMF bridge |
| D3 | PASS. 이동·취소 판정, odom stale, clock pause, 복구 |
| D4 | PASS. 관제 없이 Fleet 단독 5개 사례의 Action·RMF 결과, pose 및 정상 종료 |
| D5 | PASS. 관제 취소 이후 원래 Action 결과와 booking 취소, 정지 pose, 목적지 예약 해제, 충전소 복귀 |
| D6 | BLOCKED. 본체 전체 작업용 graph 및 waypoint 매핑 |
| D7 | BLOCKED. 두 로봇 등록과 영향 분리 |
| D8 | BLOCKED. 동시 이동 해제·교차 협상 근거 |
| D9 | BLOCKED. zone-lane 결합 및 ack 미검증. 백엔드 인터락 단위 시험 통과 |
| D10 | BLOCKED. dispatch 및 장비 executor |
| D11 | BLOCKED. L1에 요청 원장과 본체 재시작 시험기 없음 |
| D12 | BLOCKED. L1에 요청 원장 없음 |
| D13 | PARTIAL. 단일 로봇 각 모드에서 실제 송신자 및 목표 4개 확인. 세대별·혼합 backend 배타성 미검증 |
| D14 | BLOCKED. Benchmark 이벤트 producer 및 집계 도구 미연결 |
| D15 | BLOCKED. 선택 SHA에 Dashboard 서버 미포함 |

초기 D5 재검증에서 관제의 DDS 매칭이 끝나기 전에 요청을 보냈고 작업이 거절됐다. 하네스가 관제 내부의 기존 readiness 판정을 관측하도록 바꾼 뒤, L1 D5만 재실행해 종료 코드 0을 확인했다. 증거는 `/tmp/rmf-e2e-l1-cancel-ready/D5`에 있다.

L1 관제 회귀는 D2의 테스트 종료 시 기존 relay와 일부 Fake 자식이 SIGINT 코드 -2로 종료한 경우를 로그에 보존한다. 동작 검증 PASS와 별개로, D4는 launch 자식 3개의 정상 종료를 사례마다 요구한다.

## C2/C3 인계 쌍 최종 판정

기존 실행을 중단하거나 전체 시나리오를 재실행하지 않았다. 빌드부터 컨테이너 정리까지 7분 47초였고, 컨테이너 종료 코드와 정리 코드는 모두 0이었다. 실행 중 D5는 기동 3초 시점에 확인했으며 210초 제한 안에 완료했다. 전체 15개 시나리오에서 테스트 타임아웃과 최종 FAIL은 없었다.

| 판정 | 시나리오 |
|---|---|
| PASS (5) | D1–D5 |
| PARTIAL (3) | D7, D11, D13 |
| BLOCKED (7) | D6, D8–D10, D12, D14–D15 |
| FAIL (0) | 없음 |

| ID | 마지막 근거 및 남은 범위 |
|---|---|
| D1 | 협동3 132개 단위 시험. T001 SUCCESS와 예약 해제, Fake launch 정상 종료 |
| D2 | 양쪽 모드 복귀 성공. FSM 관제와 RMF bridge가 각각 MoveTo 4개를 송신 |
| D3 | odom stale·clock pause 뒤 취소와 복구. 복구 후 이동 completed |
| D4 | stale를 포함한 5개 사례 통과. 사례마다 launch 자식 3개 정상 종료 |
| D5 | 원래 MoveTo 결과 CANCELED(5), success=false. RMF booking 취소 뒤 1.4초 정지 pose를 관측했고, 이후 목적지 예약 해제와 충전소 복귀 확인 |
| D6 | 전체 작업 경로용 graph와 매핑 필요 |
| D7 | 두 로봇 순차 이동, 동시 goal 차단, 직접 RMF 우회 요청 취소, 정지와 재개 PASS. 개별 취소·offline 영향 분리 미검증 |
| D8 | 동시 이동 제한 하에서 실행. 교차 협상 및 간격 미검증 |
| D9 | 기존 RMF 백엔드 인터락 단위 시험 PASS. zone-lane 및 장비 승인 결합 미검증 |
| D10 | 본체 dispatch 및 장비 executor 미구현 |
| D11 | 이동 중 관제 SIGKILL, 새 관제의 기존 booking 취소, 정지 확인 뒤 원장 해제 및 새 이동 PASS. 세 crash window 전체와 relay·RMF 재시작 미검증 |
| D12 | C2 중간 쌍 원장 단위 9개, 인계 쌍 10개 통과. DDS 중복 요청과 terminal 이후 재호출 미검증 |
| D13 | FSM/RMF 단일 로봇과 두 로봇 RMF 송신자 확인. 세대별·혼합 backend 소유권 미검증 |
| D14 | Benchmark producer와 도구 미연결 |
| D15 | 선택 SHA에 Dashboard 서버 미포함 |

실행 당시 생성된 JSON과 로그는 보존했다. `/tmp/rmf-e2e-l23-verified/reviewed-results.json`에서 live 일부를 확인한 D7, D11, D13을 PARTIAL로 기록한다. 원본 `results.json`에는 실행 당시의 판정을 보존한다. D5 정지 구간의 재검토는 `D5/cancel-review.json`에 기록했다.

로컬 증거는 `/tmp/rmf-e2e-l1-final`, `/tmp/rmf-e2e-l1-verified`, `/tmp/rmf-e2e-l23-c2`, `/tmp/rmf-e2e-l23-verified`에 보관한다. 원시 로그와 DB는 커밋에 포함하지 않는다.
