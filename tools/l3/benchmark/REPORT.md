# Level 3 Benchmark 실행 보고

기준 SHA와 재현 명령은 [인계](HANDOFF.md)와 [README](README.md)에 있다. 정량 평가 도구는 Python 표준 라이브러리 기반이다. Fake 실행은 노트북의 호스트 ROS Jazzy와 Open-RMF 패키지를 사용한다.

과거 PoC 6의 Fake 소환·복귀·비상정지·재개와 PoC 2의 Isaac 자세 관측은 [기능 평가](ASSESSMENT.md)에 포함한다. 이전 기록에 S01과 대응하는 소요 시간 표본은 없었다. S01은 요청→목적지 조건, Action 성공 및 backend terminal 관측까지의 monotonic wall time을 측정한다.

## CPU/Fake S01 반복 결과

ROS Jazzy, Python 3.12.3, RMF fleet adapter 2.7.2, 도메인 154, localhost Fast DDS. 기준 소스 12개 패키지를 독립 경로에서 빌드했다. 단일 로봇이 동일 Fake MoveTo로 3 m를 이동했다. 성공은 0.2 m 이내 위치, 관제 상태, 신규 Action 성공 및 RMF에서 task completed를 확인한 경우로 정의했다. 세 쌍은 각각 새 프로세스, DB 및 RMF schedule 파일에서 FSM→RMF 순서로 실행했다. 단위 테스트 최종 13건 PASS.

| 관측값 | FSM | RMF | RMF−FSM |
| --- | ---: | ---: | ---: |
| 성공 | 3/3 | 3/3 | 0%p |
| 요청→완료 평균 | 3.958 s | 6.303 s | +2.345 s (+59.2%) |
| 요청→완료 범위 | 3.821–4.051 s | 5.948–6.488 s | |
| 평균 처리량 | 0.253 task/s | 0.159 task/s | -0.094 task/s |
| 시작→요청 준비 평균 | 8.489 s | 12.537 s | +4.048 s |

RMF의 관측 준비 경로는 schedule, adapter 및 relay 시작과 등록 확인을 포함한다. 공통 요청 완료 조건 외에 RMF task 종결 확인이 포함되므로 이동 자체의 지연과 분리해서 해석한다. 처리량은 단일 요청 완료 시간의 역수다. 표본 3개와 고정 실행 순서의 영향으로 일반화 및 유의성 검정은 하지 않았다.

최종 반복 세트 FSM `s01-fsm-65d42f323d5d` / `s01-fsm-a52bb593e417` / `s01-fsm-f1288510b7a1`. RMF `s01-rmf-12986fdc6098` / `s01-rmf-3e014c1c54c6` / `s01-rmf-d3fc7b683c2a`.

## 실패 및 미측정

| 시도 | 결과와 수정 |
| --- | --- |
| smoke | sandbox DDS 인터페이스 조회 제한, RMF upstream launch 도메인 141 고정. 이후 도메인 154에서 같은 노드를 로컬 relay로 실행 |
| smoke2–3 | upstream 테스트에서 계승한 GoalInfo UUID 필드 오류 및 benchmark 관제 자식 잔존. UUID 경로 수정, 직접 실행 및 후속 정리, 본 실험 프로세스만 종료 |
| smoke4 | FSM 성공, RMF 소환 접수 거절. 준비 조건에 Action 서버 준비를 반영하는 관제 CHARGING/WAITING 상태 및 빈 작업 ID 추가 |
| smoke5 | 동일 준비 기준 FSM·RMF 성공 |
| repeat5 | 각 3/3 성공. schedule 참가자 registry가 호출 경로에 남는 것을 발견해 최종 통계에서 제외 |
| final-smoke / final-retry | 커밋된 실행기의 첫 FSM 실행은 일시적 포트 점유로 사전 중지, RMF는 성공. 포트 해제 확인 뒤 두 backend smoke 성공 |
| isolated-repeat | 실행별 schedule 상태 초기화 후 일부 초기 실행에서 RMF task API DDS 발견 지연으로 실패. 3 s 공통 안정화 조건 추가 |
| settled-repeat | 동일 준비 조건으로 최종 비교 |

배정·실행 구간 시간, 측정 이동 거리, 위치 샘플 기반 최소 거리, 가동률, 취소·정지·장애·복구 및 안전 지표는 S01에서 미측정이다. Isaac, L2 교통과 장비, L3 배정과 Compose는 NOT TESTED다. 과거 시점의 원본 transcript 및 현재 비교 가능한 정량 값은 NOT RECOVERABLE이다. 문서에서 확인한 검증 항목은 [historical 입력](evidence/history/observations.jsonl)으로 분리했다.

## 근거와 재현

- 실행별 가벼운 지표와 비교표는 [metrics.json](evidence/s01/metrics.json), [comparison.csv](evidence/s01/comparison.csv), 시간 창과 설정 해시는 [manifest.json](evidence/s01/manifest.json)에 보존했다.
- 그래프는 [완료 시간](evidence/s01/1-successful_completion_s.svg), [성공률](evidence/s01/1-success_rate.svg), [처리량](evidence/s01/1-throughput_tasks_s.svg)이다.
- 원본 stdout/stderr, ROS 로그, DB, 입력 이벤트는 실행 PC의 `/tmp/l3-bench-runtime/<series>/<run_id>/`에 있다. 반복 세트 크기는 약 687 kB이고 빌드 로그는 같은 로컬 디렉터리의 `build.stdout`, `build.stderr`다. 원본은 Git 공유 자료에 포함되지 않았다. 실행 PC에서 접근해 UUID·상태·타임스탬프를 검토할 수 있다.
- [README](README.md)의 S01 명령에 `--repeat 3`을 적용한다. 결과 폴더를 분리한 뒤 `python3 -B benchmark.py "$RUN_DIR"/fake/*/events.jsonl --out "$RUN_DIR/report"`로 재생성한다. Isaac은 [INTEGRATION](INTEGRATION.md)의 passive 명령을 사용한다.

## 2차 CPU/Fake 예비 실행

동일한 기준 SHA와 ROS Jazzy 빌드를 재사용했다. 모든 비교는 도메인 154에서 실행별 DB 및 schedule을 사용한다. 첫 smoke는 실행 가능 여부를 확인했고, 아래 2차 계측 세트는 Action 상태와 pose를 추가로 수집했다. 시나리오/backend별 1회이며 두 세트를 합산하지 않았다. S01 1차 수치와 파일은 그대로 사용한다.

| 시나리오 | FSM | RMF | 관측 |
| --- | --- | --- | --- |
| S01 회귀 | 1/1 | 1/1 | 이전 성공 조건 통과 |
| S02 연속 소환 | 3/3 | 3/3 | Makespan FSM 13.995 s, RMF 19.952 s. 종결 뒤 요청 간격 포함 |
| S03 독립 동시 이동 | 2/2 | BLOCKED | FSM Action 실행 중첩 3.200 s. 기준 RMF adapter는 robot1만 등록 |
| S07 작업 취소 | BLOCKED | BLOCKED | 공통 소환 응답에서 취소 대상 작업 ID를 받을 수 없음 |
| S08 유휴 offline 후 복구 | 1/1 | 1/1 | 관제 OFFLINE 및 pose 공백 확인, 재기동 후 소환 성공. 감지→복구 FSM 3.593 s, RMF 4.805 s |

17개 단위 테스트가 통과했다. ROS passive 수집기는 빈 격리 도메인에서 구독 초기화와 종료를 확인했다. 이는 구독 시작 검증이며 Isaac 메시지 수신은 미검증이다. S08은 의도된 유휴 Fake 스택 종료 및 복원이며 이동 중 stale·취소·정지, 재시도 중복 방지 및 물리 정지는 미검증이다. S04–S06 및 S09–S11의 통합 실행은 미검증이다. 실행 시간이 관측되더라도 현재 노트북 부하와 적은 표본으로 최종 성능 판단을 하지 않는다.

[2차 manifest](evidence/v2/manifest.json)에 최초 및 계측 추가 실행 ID, 시간 창, 설정 ID, 상태, 부하와 RAM을 기록했다. [2차 실행별 지표](evidence/v2/metrics.json), [비교 CSV](evidence/v2/comparison.csv), [S02 완료시간](evidence/v2/2-successful_completion_s.svg), [S08 복구](evidence/v2/4-recovery_s.svg)가 시연 검토 근거다. 원본 stdout/stderr, 구성 snapshot, ROS 로그와 시간 단위가 있는 JSONL은 실행 PC의 `/tmp/l3-bench-v2`에만 있다. 디렉터리 및 크기는 manifest를 참조한다. 재현은 [README](README.md)의 `run_fake.py --scenario S02` 또는 S03/S07/S08을 사용한다.
