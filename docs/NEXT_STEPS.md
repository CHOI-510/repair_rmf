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


## A02 · L2 Traffic · 2026-12-13

본체 Adapter + 실제 Jazzy Schedule + CPU/TimedFake에서 L2 E2E 8개, 기존 PoC 1 E2E 5개, 단위 31개 PASS. 양방향 병목에서 양쪽 itinerary revision 승인, 양보 로봇의 정지 대기·재개, 최소 간격 2.278 m, 두 RMF 작업 완료를 검증했다. 이동 중 재협상, 승인·Action 종결 지연 및 Lane Closure도 포함했다. 관제 인터락 결합과 실측 graph 검증이 통합 선행 조건이다. [A02 결과 및 재현](../REPORT.md)

## A02 · 협동3 예약 및 재시작 검증 · 2026-12-13

협동3 A01의 `6fdbeda302981981e42e6bb790f99a25b081368c`를 Git archive로 추출하여 재현했다. Jazzy CPU 이미지, Docker `--network none`, DDS domain 141, LOCALHOST를 사용했다. 원본 A01과 `repair_interfaces`는 수정하지 않았다.

- 관제의 구역 잠금 스냅샷은 `{구역: 장비}` 객체다. 기존 Adapter는 목록만 받아 관제 재시작으로 복원된 잠금을 거부했다. Adapter에서 두 형식을 받아 lane 집합을 계산하고, 잘못된 소유자 값은 기존 lane 상태를 보존한다.
- `control_backend.launch.py`에 선택적 `ownership_db`와 `zone_lanes_file`을 연결했다. `ownership_db` 사용 시 Adapter는 관제 SQLite를 읽기 전용으로 조회한다. Adapter 기동 이후 제출된 미해제 예약, 대상 로봇, Jazzy Direct booking ID가 일치해야 MoveTo를 만들 수 있다. 이전 세션의 열린 예약은 관제 복구에 남긴다. 두 인자는 기본값이 비어 있다.
- 협동3 CPU 157건, D7/D11 13건, 본체 단위 26건 및 L2 단위 8건 PASS. D7은 정지가 확인되지 않은 robot1이 transit 권한을 유지하고 별도 lane의 robot2도 출발할 수 없음을 확인했다. 장비 명령·동선 잠금 복원과 DB 커밋 전 권한 유지도 포함했다.
- 실제 Schedule/Adapter의 strict 두 로봇 병목 fixture와 협동3 관제의 단일 transit 검증은 별도 실행이다. 협동3 관제에서 strict 두 로봇 동시 주행을 검증하려면 관제의 동시 transit 허용 계약과 그 계약을 검증할 graph가 필요하다.
- Jazzy 패키지 합동 빌드 12개와 최종 Adapter 패키지 재빌드 PASS. PoC 1 실제 Schedule/CPU Fake 5건 및 strict L2 8건 PASS. 양방향 병목 최소 관측 간격 2.279 m, 이동 중 lane closure 3.061 m. 두 작업의 RMF 종결, Action 종결·pose 및 정상 프로세스 종료를 관측했다.
- 협동3 D10 Fake와 실제 Dispatcher를 연결한 11개 시나리오의 SQLite 결과를 확인했다. 장비 무응답 시 `forklift_area` 잠금이 남았다. 두 방향의 오배정 실행은 거절됐다. 실행 중 장비 offline 전환 및 관제 backend의 무중단 전환은 기존 fixture에서 지원되지 않는다.
- 재시작 시험 초기 실패는 정지 확인 직후의 원장 조회 경쟁, 구역 스냅샷 형식 불일치, 비동기 Summon 접수의 의미 해석, 그리고 테스트의 `ros2 run` 프로세스 종료 처리 순이었다. Summon 접수 이후의 새 원장 행·Action·pose로 실행 차단을 판정한다. 관제 실행 파일에 직접 SIGINT를 보내고 launch 부모가 자식 종료를 관리하게 했다.
- 최종 설치본에서 관제만 재시작했을 때 기존 RMF booking은 `canceled`, SQLite 예약은 정지 확인 뒤 `stopped`로 해제됐다. 관제와 Schedule·Adapter·relay를 함께 재시작했을 때 기존 RMF booking은 관측되지 않았고, Fake Action UUID `0dd84adcd8504ee6be413ed1105e8bfd`는 CANCELED, pose는 `(-14.825, -7.7)`에서 22초간 정지였다. 미확정 booking은 열린 상태였으며 새 원장 행·MoveTo가 없었다. 테스트 DB에 주입한 장비 잠금은 재시작한 관제를 통해 lane 1에 적용됐다. 테스트용 수동 해제 후 lane이 열리고 새 요청은 `(-12.5, -7.7)`에서 완료됐다.
- 해제한 wire ID 재송신과 원장 밖 Direct ID는 관제를 종료한 뒤에도 Adapter에서 취소됐다. 두 경우 모두 추가 MoveTo와 pose 변화가 없었다. 현재 세션의 열린 ID를 복제해 다른 본문을 전송하는 경우, Schedule만 단독 재시작하는 경우, 운영 장비 및 실측 graph는 검증하지 않았다.
- 원본은 로컬 [재시작 관측](../evidence/a02-resume.3uCZ9V1M/restart-packaged/recovery_observation.json), [최종 콘솔](../evidence/a02-resume.3uCZ9V1M/live-packaged.log), [보존 폴더](../evidence/a02-resume.3uCZ9V1M/portable/)에 있다.
- 최종 패키지로 협동3 FSM 및 RMF 소환, 복귀, E-stop 정지와 재개를 다시 실행했다. 두 경로 모두 최종 pose와 Action 상태를 확인했고 RMF 경로는 completed 3건·canceled 1건이었다. 두 테스트의 정상 종료도 확인했다.

## A02 · L1 sim-time TF와 strict L2 통합 · 2026-12-13

- RMF itinerary 시각과 TF/odom stamp는 공유 ROS 시간, Action timeout·취소 후 정지 확인·센서 수신 watchdog은 monotonic 시간, SQLite 제출 세션 경계는 wall time을 사용한다. `use_sim_time`은 TF와 /clock, 초기 map localization, 최신 TF 및 odometry가 필요하다. clock 역행 시 해당 Adapter 세션은 offline으로 유지한다.
- strict는 두 로봇의 itinerary 실행 백엔드와 동시 주행 명시 설정을 요구한다. 최신 협상 승인 revision, Action의 종결, 종료 이후 갱신된 TF와 낮은 odom 속도, 일정한 정지 pose를 모두 확인한 뒤 교체한다. 구역 잠금·명령 소유권·기본 FSM 권한 계약을 유지했다.
- CPU/Fake domain 165의 실제 Jazzy Schedule에서 단위 14건, TF strict E2E 4건 PASS. 양방향 병목 2.278 m, 양보 1.193 ROS 초(정지 샘플 12개), 이동 중 계획 교체 2.259 m. 정상 두 시나리오가 모두 협상 승인 revision으로 완료됐고 관측한 협상은 3/3 resolved였다. 추가 취소 및 /clock 정지에서는 Action 취소와 재출발 차단을 확인했다.
- GPU/Isaac 백엔드 자체와 운영 그래프에서는 실행하지 않았다. [GPU 인계](../HANDOFF.md)
- Schedule 단독 SIGKILL·respawn의 최초 검증에서 기존 승인으로 교체 MoveTo가 나갔다. strict Adapter는 Schedule startup UUID 또는 DDS writer가 바뀌거나 사라지면 해당 세션의 승인을 폐기하고 격리한다. 수정 후 실제 Schedule 미러 재동기화, 기존 Action 및 작업 두 건의 취소, 정지 pose 유지와 신규 Direct의 `Uncommissioned`를 확인했다. RMF 미러는 복구되며 strict 구동 재개에는 Adapter 재시작과 기존 Action·관제 원장 상태 확인이 필요하다.
- 고정 A01 관제와 strict TF Adapter를 `ownership_db`로 연결해 두 로봇을 소환했다. 두 Summon은 접수됐으나 SQLite에는 첫 booking 1건만 열린 상태였다. 관제가 두 번째 booking을 단일 transit에서 보류해 양자 승인과 MoveTo는 발생하지 않았다. 현재 관제 계약을 보존했으며 동시 주행은 관제에서 별도로 승인·검증해야 한다.
- Schedule 경계 변경 후 영향 범위에서 이동 중 계획 교체를 다시 통과했고, 최종 TF·정지 단위는 clock 역행 격리 포함 15건 PASS다. Schedule spawn과 관제 연결 결과 및 최초 실패는 후속 portable 증거에 있다.

## A02 · A01 Nav2 명령 계약 및 DB v8 · 2026-12-13

- [wire 계약](L2_ITINERARY_CONTRACT.md)과 `tools/l2/contracts/`의 JSON fixture, CPU 소비자, 테스트를 보존했다. 선택적 `l2_command`는 booking·robot·Action UUID·Set/itinerary revision·경로·시각 및 대기를 함께 보낸다. 기존 `l2_itinerary` 타입 및 기본 TimedFake 경로는 유지했다.
- 실제 Jazzy Schedule, domain 165·LOCALHOST, 전용 ROS_HOME에서 v1 교체, terminal 2.5초 지연, 경로 이탈, /clock 정지, Schedule 재시작을 확인했다. stale terminal, revoked/unbound/만료 UUID, clock reset 격리 및 DB 경계는 관련 단위 검증에 포함했다. 최종 영향 범위 테스트 22건과 Jazzy 빌드가 통과했다.
- A01 `d82af4f`의 DB v8 원장 API를 사용한 2대 strict/TF CPU 시험에서 두 작업이 완료됐다. Action UUID 10개가 각 booking의 명령과 일치했고 관측 최소 간격은 2.279 m였다. 두 booking의 원장 권한은 유지됐고 one-shot grant는 소비되지 않았다. 이는 관제의 transit 정책까지 연결한 시험과 구분한다. direct 허가 경쟁에서는 두 요청 중 하나만 permit을 소비했고, 중간 경유점과 같은 목적지의 재실행은 거절됐다.
- 원본 A01 패치의 줄 번호 적용은 구문 오류로 실패했다. 별도 후보에 이식했고 `require_move_permit`와 strict의 동시 설정은 시작 단계에서 명시적으로 거절한다. Nav2 실행기에 대한 실제 추종·정지, 실측 허용 오차 및 A01의 per-segment 실행권은 후속 범위다.
