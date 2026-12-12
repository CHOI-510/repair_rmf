# 현재 범위

- 공식 Demo의 Phase 2 및 협동3의 Phase 3~5 분석 산출물은 이 저장소 docs에 보존했다. Phase 2의 빈 캐시 Setup 오류 및 정상 종료 실패는 별도 이슈로 남긴다.
- 협동3 PR #19 기준으로 단위 77개, RMF 미설치 빌드 11패키지, Fake T001 기본 reservations 성공을 확인했다.
- PoC 1은 임시 graph 및 기존 Fake MoveTo만 구동한다. 배터리 상태는 명시적인 fake SOC이고 실제 배터리·Isaac·Nav2 운행의 검증으로 해석하지 않는다.
- PoC 2는 승인 후 수행한다. 명령을 비활성화한 상태에서 Isaac robot1의 AMCL/TF 및 점검 지점의 좌표 일치, QoS, freshness, clock 및 DDS를 먼저 재현한다.
- 동일 작업 중 Stop 또는 timeout 이후 종결이 증명되지 않으면 모션 슬롯을 비우지 않는다. 늦게 수락된 goal은 취소한다. 이동 실패는 구분된 원인과 RMF 취소로 남긴다.
- 다중 로봇 교통과 장비 구역 잠금은 후속 단계다. PoC 6의 방식 A와 잠긴 구역의 경로 중간 통과 회귀 요구사항을 유지한다.

## PoC 1 실제 검증

- 2026-12-12, Phase 2에서 준비한 Ubuntu 24.04/Jazzy 컨테이너의 RMF Fleet Adapter Python 2.7.2와 Traffic 3.3.3. Docker 네트워크 격리, Fast DDS, 도메인 141, LOCALHOST, wall time. 협동3 Fake 서버와 인터페이스는 기준 SHA를 복제한 별도 빌드를 읽기 전용으로 사용했다.
- 성공은 실제 Schedule participant robot1, 초기 map pose 및 fake SOC 100%, 지정 작업 수락, 실제 ROS Action UUID, 3.000m 이동, Action SUCCEEDED, RMF completed까지 확인했다.
- 취소는 RMF cancel 접수와 Stop callback, Action CANCELED, Fake pose 정지를 검증했다. timeout과 stale pose도 Action CANCELED 및 pose 정지를 확인했다. stale 중 새 직접 요청은 Uncommissioned로 거절됐고, 종결과 새 pose가 확인된 뒤 direct 요청 허용 상태로 복귀했다.
- 이동 실패는 Fake MoveTo의 ABORTED 및 success=False를 확인했다. 어댑터는 오류 원인을 기록하고 RMF 작업을 취소하므로 RMF 최종 상태는 canceled다.
- 최종 E2E 5개 사례는 매번 프로세스 3개 정상 종료 및 다음 사례 재실행을 확인했다. 별도 단위 테스트 4개는 중복 Activity, 늦은 goal 수락 취소, 이전 goal 결과 무시, 수락 전 Stop 슬롯 보유를 검사한다.
- PoC 1의 첫 시험에서 상태 수집기의 ASGI 자동 인식이 실패했다. ASGI3 명시 이후 최종 다섯 사례에서 실제 상태 이벤트를 수신했다. 가속 제어, 실제 Nav2 정지, Isaac 좌표 정합, 다중 로봇 조율 및 PR #19 장비 통과는 아직 검증 범위 밖이다.
- [최종 콘솔](../evidence/poc1/console.log) · [stale 로그](../evidence/poc1/stale.launch.log) · [단위 테스트 로그](../evidence/poc1/unit.log)

## PoC 6 (Fake) 결과 · 2026-12-12

PARTIAL. 협동3 브랜치 feat-26-rmf-level1 에 move_backend:=fsm(기본) · reservations(별칭) · rmf 를 연결했다. 단위 111개, RMF 미설치 smoke(T001), 격리 컨테이너의 fsm · rmf 소환 · 복귀 · 비상정지가 통과했다. PoC 2 는 이동 없는 관측으로 PARTIAL: /clock · scan · odom · TF · lifecycle 정상, amcl_pose 는 정지 중 주기 발행 없음(request_nomotion_update 에는 응답). [관측값과 재개 지점](LEVEL1_HANDOFF.md)

## TF 위치 소스 · PoC 2 · 2026-12-12 17:30

구현: pose_source:=tf(adapter) · rmf_pose_source:=tf(협동3 관제). sim time 대비 TF stamp, stamp 전진(wall 1 s), /clock 정지 · 역행, 초기 amcl_pose 1건을 확인한다. 로봇별 /robotN/tf · tf_static 구독. 기본값은 amcl(Fake) 그대로. 단위 테스트: 협동3 117개, repair_rmf 10개(motion 4 + TF 6). 17:30 시점에는 PARTIAL.

### 2026-12-12 17:45 · PoC 2 PASS (관측 전용)

footprint 0.67/0.87, stale 시 fleet state offline, 측위 전 미등록, clock pause · reset 을 실측했다. repair_rmf 12개 · 협동3 117개 · Fake E2E PASS. [수치](LEVEL1_HANDOFF.md)

### TODO (PoC 3 전, 순서대로)

1. 순간 tf_stale 오탐: **원인 미확정 · 코드 수정 안 함** (아래 분석).
2. clock reset 후 Nav2 재시작이 필요하다. 운영 절차 또는 lifecycle reset 자동화를 정한다.
3. 실이동 전: RMF use_sim_time(adapter 는 현재 wall time 만 허용), goal_timeout 12 s 와 fake SOC 재설정, Isaac 용 fleet · nav graph 분리 (PoC 5).
4. odom 수신 중단을 별도 사유로 구분 (지금은 tf_stale).
5. 정지 판정에 odom 속도 결합.
6. 측위 유효성: amcl_pose 1건 수신만 본다. covariance · scan 정합 기준을 정한다.
7. 관제 노드 전체(move_backend:=rmf, rmf_pose_source:=tf)를 Isaac 에서 확인.
8. task_state_relay 종료 시 KeyboardInterrupt traceback 정리 (동작 영향 없음).

### TODO 1 분석 · 순간 tf_stale (2026-12-12, 로그만 분석 · Isaac 재실행 없음)

관측: adapter 로그에 tf_stale(1797064792.826) → fresh(…792.926). 1 tick(0.1 s) 지속, 1회. 관제 관측 프로세스(control_tf.py)를 띄운 지 약 3초 뒤이고, 같은 무렵 그 프로세스가 첫 데이터를 받기 시작했다. 의도한 일시정지(…799.5)보다 6.6초 앞이다. 17:21 세션 adapter 로그에는 일시정지 · EKF 종료 외의 stale 전환이 없었다.

판정식: age = clock − TF stamp 가 -0.2 ~ 0.5 s(sim) 밖이면 tf_stale. 평소 odom→base_link age 는 약 0.02 s 다. 로그에 age 를 남기지 않아 어느 쪽 경계를 넘었는지 알 수 없다.

가설 (검증 안 됨):
- A. 구독 큐 비대칭: adapter 는 단일 스레드 executor 다. /clock 은 depth 5(best effort)라 밀리면 최신만 남고, TF 는 depth 100(reliable)이라 옛 것부터 처리한다. executor 가 잠깐 밀리면 새 clock 과 옛 TF 를 비교해 age > 0.5.
- B. 새 participant 가 붙는 동안 ekf 의 TF 전달만 wall 0.28 s(1.8배속의 sim 0.5 s) 이상 지연.
- C. 반대로 clock 전달이 밀려 age < -0.2.

수정하지 않은 이유: 임계값 확대나 'N tick 연속' 유예는 실제 TF 중단 감지도 늦춘다. 원인을 모른 채 바꾸지 않는다.

PoC 3 첫 관측 때 할 일: TF_POSE 전환 로그의 tf_stamp · sim_now · age · wall_since_clock · wall_since_tf(2026-12-12 17:48 추가, 판정 로직 무변경)를 보고, 정지 상태에서 노드를 새로 붙였다 떼며 재현한다. A 면 TF 를 다 처리한 뒤 판정하도록 구독/판정 순서를 바꾸고, B 면 wall 유예를 정한다. 재현 전에는 이 오탐이 이동 작업을 취소시킬 수 있다고 본다.


## 2026-12-12 밤 · L1 안정화 (CPU/Fake, GPU · Isaac 미사용)

기준: 협동3 main fccb66f(#29), feat-26-rmf-level1 5a53689 (PR #28 Draft, 병합 안 함), repair_rmf agent/l1-integration. 다른 브랜치의 고정 SHA 와 Phase C · D 는 [INTEGRATION_PLAN](INTEGRATION_PLAN.md).

### 결과

| 검사 | main 반영 전 aadd520 | 반영 후 4a98ec0 | 수정 후 cc986ca |
|---|---|---|---|
| 협동3 ./test.sh | 117 | 117 | 122 |
| RMF 미설치 fsm smoke (T001) | PASS | PASS | PASS |
| fsm · rmf 백엔드 E2E | 미실행 | 8/8 | 8/8 |

수정 후(repair_rmf 1fd6ead): 단위 19 PASS · PoC 1 E2E 5/5 · sim time E2E(이동 · 취소 · odom 중단 · clock pause · 복구 · 판정 도구 · preflight 거절) PASS · L1 도구(e1df6a6) 6 PASS 1 skip 및 장애 복구 harness PASS. E2E 는 ec0c27e 에서 실행했고 1fd6ead 는 단위 테스트만 바꿨다.

### 바뀐 것

- `use_sim_time` 허용(pose_source:=tf 만). **발견한 결함**: sim time 타이머는 /clock 이 멈추면 감시도 멈춘다 → steady clock 타이머.
- /clock 은 값이 바뀔 때만 진행. TF 위치 소스는 odometry/filtered 최신성 필수(`no_odom` · `odom_stale`), 정지 판정에 yaw 와 odom 속도 추가.
- stop 중 비종결 Action 결과는 슬롯 유지. 응답 없던 RMF 요청은 늦은 응답 확인 → 취소 → 정지 확인 뒤 해제.
- `scripts/poc3.py`(읽기 전용 preflight · 판정), `scripts/verify_sim_tf.sh`, `tests/tf_backlog_repro.py`.
- 변경 파일: repair_rmf adapter.py · tf_pose.py · 위 새 파일 · 테스트 / 협동3 rmf_backend.py · tf_pose.py · 테스트 · README.

### 순간 tf_stale (TODO 1) · 원인 여전히 미확정

`tests/tf_backlog_repro.py`: executor 를 0.5 s · 1.0 s 멈추면 일시적 tf_stale(0.5 s 에서는 odom_stale 도), 0 · 0.1 s 는 없음. clock(queue 5)은 최신만, TF(queue 100)는 옛 것부터 처리하기 때문이다. 가설 A 가 코드상 가능하다는 근거일 뿐 Isaac 원인 확정이 아니다. 임계값은 바꾸지 않았고 stale 로그에 `tick_gap` 을 추가했다.

### 남은 것

- Isaac 이동 · 취소(PoC 3) 미검증. preflight 는 실측 waypoint 부족으로 통과할 수 없다(의도).
- odom 정지 임계 0.02 m/s · 0.05 rad/s, 도착 허용 0.2 m · 0.25 rad 는 미실측. odom 필수 조건도 Isaac 미관측.
- 측위 유효성은 여전히 amcl_pose 1건 (covariance · scan 정합 기준 없음). clock reset 뒤 Nav2 재시작은 수동.
- 관제 재시작 시 남은 RMF 작업 · 격리 상태 복원 없음 (INTEGRATION_PLAN C2). task_state_relay 종료 traceback 은 손대지 않음.

### 내일 Isaac

[INTEGRATION_PLAN 5절](INTEGRATION_PLAN.md). preflight PASS 전에는 observe_only 를 끄지 않는다.

## 태그 rmf-l1-stable-20261212 의 정확한 SHA

- repair_rmf: 3a42bcb1bfff41bf010a858bbf95ed783ca17262
- 협동3: 5a536899443a129df97344d06e6197abee050447

## L1 Desktop CPU/Fake 최종 검증

고정 협동3와 L1 integration을 네트워크 격리 Docker에서 함께 빌드했다.
PoC 1과 sim-time TF의 Fake 이동·종결 및 장애 복구를 확인했다. 검증
브랜치 단독 관측 CLI와 일부 Fake 노드의 정상 종료에 제한이 있어 종합
PARTIAL이다. 실제 주행은 두 번째 실측점과 경로 검토가 남아 BLOCKED다.
[보고서](../DESKTOP_L1_REPORT.md)에 SHA와 로컬 증거를 기록했다.

## L1 Observer 및 GPU preflight 후속

소스와 설치 경로에서 같은 TF 모듈을 사용하도록 Observer를 패키지에
포함했다. 두 charge waypoint 실측 근거, shop 지도, graph 및 로봇 준비도
중 하나라도 누락되면 새 preflight가 BLOCKED를 반환한다. 실제 charge_B
실측 전에는 관측 전용을 유지한다.
[검증 결과](../L1_PREFLIGHT_REPORT.md)와 [GPU 인계](../GPU_HANDOFF.md).
