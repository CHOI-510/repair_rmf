# 지표 정의

| 지표 | 계산 및 단위 |
| --- | --- |
| 요청, 성공, 실패, 취소, timeout, 미종결 | 고유 논리 요청별 최종 상태. 누락 또는 상충 terminal은 미종결. 고아 결과는 진단 |
| 성공률 | 성공 / 전체 요청, 0–1 |
| 배정 지연, 큐, 실행, 전체 지연 | assignment−request, start−assignment, terminal−start, terminal−request (s). 완료 시간 집계는 모든 관측 terminal을 포함하며 성공 작업 시간도 별도 표기 |
| 준비 시간 | 동일 clock의 run_start에서 첫 요청까지의 소요 시간 (s). 프로세스 시작 및 준비 조건 충족 포함 |
| Makespan | 모든 요청이 관측 terminal에 도달한 경우 마지막 terminal−첫 request (s) |
| 처리량 | 성공 수 / makespan (tasks/s) |
| 로봇별 작업 수 | 배정 이벤트에서 확인한 작업 수. 배정 신호 미측정이면 null |
| 분배 편차 | 모든 로봇과 전체 요청의 배정을 알 때 로봇별 작업 수 모표준편차 |
| 로봇별 거리, 대기, 가동률 | 상위 수집기의 합계 m, 합계 s, 동일 실행 창과 시계의 active_duration/makespan |
| 협상, 양보, 대기, closure, 잠금, 충돌, 위험 | 해당 관측 이벤트 개수. 명시적으로 관측 범위를 닫을 수 있을 때 0 |
| 최소 로봇 거리 | 입력의 관측 최솟값 (m) |
| 취소→terminal, 취소→정지 | 각각 cancel_requested부터 종결과 정지 확인까지 (s) |
| 장애 감지, 복구 | fault→fault_detected, fault_detected→recovered (s) |
| 장애 뒤 성공률 | after_fault에 해당하는 요청 중 성공 비율 |
| 중복 실행 및 상태 혼선 | 명시적인 탐지 이벤트 수 |

동일 timebase와 epoch에서만 뺄셈한다. 역행 구간은 제외하고 진단한다. ROS pause는 sim time이 흐르지 않는 시간으로 남으며 wall timeout은 별도다. 동일 지표에 여러 시간 기준이 들어오면 집계값은 누락 처리한다. 거리에는 명시적인 표본 수, 주기, 최대 간격, frame을 상위 수집 기록에 남긴다. 위치 정지는 교통 대기 판정 신호로 사용하지 않는다. 0건 충돌 판정은 관측 범위에 한정한다.

실행별 통계는 n, 평균, 중앙값, 최소, 최대, 표본 표준편차다. 비교표는 측정된 실행 지표를 동일 가중치로 집계한다. 시간 지표는 실행별 작업 평균을 사용한다. 성공률은 실행별 성공률의 평균이다. 변화량은 RMF−FSM, 변화율은 100×(RMF−FSM)/FSM이며 FSM이 0이면 null이다. 표본 부족과 비교 불가를 N/A로 표시한다.
