2026-12-12 기준 구현 검토. 협동3 feature의 `scenario_fsm.py`는 요청을 로봇별 worker에 전달하고 이동, 감지 및 집기 재시도를 수행한다. `reservations.py`는 목적지 예약과 장비 인터락을 운영한다. `move_backend.py`는 동일 관제에서 FSM 직접 이동과 RMF 이동 어댑터를 선택한다. RMF는 별도 schedule, adapter, graph 및 fleet 설정을 사용한다. 작업 전체를 RMF에 넘기는 범위는 별도 검증이 필요하다.

| 항목 | FSM | RMF | 검증 상태 |
| --- | --- | --- | --- |
| 작업 접수, 로봇 선택 | 기존 관제 서비스 및 지정 로봇 | PoC 6 동일 관제 및 지정 로봇 | 기존 Fake 소환·복귀 확인 |
| 작업 자동 배정, 복합 작업 | 기존 시나리오 단계 및 worker | RMF 배정, Compose 통합 범위 확인 필요 | L3 미검증 |
| 단일 로봇 이동 | MoveTo 직접 연결 | RMF task → MoveTo | PoC 6 Fake PARTIAL |
| 다중 로봇 이동, 동시 작업 | 로봇별 worker, 예약 | 스케줄 기능, 이 프로젝트 연동 검증 필요 | 공통 2대 실험 미검증 |
| 공용 통로, 교통 협상 | 목적지 예약과 이동 중 구역 제약 | itinerary와 교통 협상 기능 | L2 구간 점유와 양보 미검증 |
| 장비 예약과 구역 잠금 | 기존 관제 인터락 | RMF 연동 검증 필요 | PoC 5 미검증 |
| 취소, 장애, 복구 | 기존 제어 및 복구 전이 | 작업 상태 및 하위 Action 연동 | 비상정지·재개 과거 Fake 관측, Isaac 취소 및 실제 정지 미검증 |
| 확장성 | 기존 로봇별 실행 | fleet 및 배정 확장 가능성 | 2→4 미측정 |
| 의존성, 운영 및 유지보수 | 기존 관제와 이동 스택 | 추가 Core, adapter, ROS 인터페이스, graph 및 fleet | 추가 프로세스와 설정은 코드에서 확인. 시간, RAM, 인력 비용 미측정 |

| 검증 범위 | 상태 |
| --- | --- |
| L1 / PoC 1 | 이전 Fake E2E 5건 PASS, 기준 HEAD 재실행 미검증 |
| L1 / PoC 2 | 과거 Isaac robot1 상태 관측 PASS |
| L1 / PoC 3 | Isaac 실제 이동 및 취소 미검증 |
| L1 / PoC 6 | 과거 Fake 단일 로봇 PARTIAL |
| L2 / PoC 4–5 | 교통 및 장비 미검증 |
| L3 | 자동 배정, Compose 및 로봇 수 확장 미검증 |

관측된 기능 근거는 Fake 소환·복귀·비상정지·재개와 Isaac pose 관측이다. RMF 협상과 자동 배정의 효과는 설계상 기대다. 단일 로봇에서도 추가 프로세스가 필요하며 지연 및 운영 비용은 별도 계측한다. 근거는 기준 SHA의 `docs/SESSION_2026-12-12.md`, `docs/LEVEL1_HANDOFF.md`, `docs/analysis/REPORT.md`다.

2차 CPU/Fake에서는 S02 연속 소환과 S08 유휴 offline 후 복구를 두 backend에서 예비 확인했다. S03은 FSM의 두 개 독립 경로가 시험 범위다. RMF S03 및 공통 작업 취소 S07은 통합 선행 조건 대기다. 최신 실행 판정과 수치는 같은 폴더의 REPORT.md와 2차 manifest를 참조한다.
