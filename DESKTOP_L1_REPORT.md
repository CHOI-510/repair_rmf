# L1 Desktop CPU/Fake Final Validation

**종합 PARTIAL.** 고정 SHA의 협동3와 repair_rmf 통합 경로는 CPU/Fake 동작 검증을 통과했다. 검증 브랜치 단독 관측 CLI는 실패했고, 일부 Fake 노드의 정상 종료와 실제 Nav2/Isaac 경로는 확인 항목으로 남았다.

| fetch 후 확인한 원격 ref | SHA |
| --- | --- |
| repair_rmf `origin/agent/l1-integration` | `aa9d042e57eb4dbd11ce41a422f6a2f7c737f856` |
| repair_rmf `origin/agent/l1-validation` | `9298b748eecc6435f49606d7399d60d7b459bf86` |
| 협동3 `origin/feat-26-rmf-level1` | `5a536899443a129df97344d06e6197abee050447` |

최종 로컬 증거는 `/tmp/desktop-l1-cpu-qa.W5r8di8f/evidence`에 있다. 이미지 ID는 `sha256:9b04c567fa221b3a5dfd47ab6f1549deda221c00cf5be224f008c1ad28ed1d51`이다. RMF fleet adapter 2.7.2, traffic 3.3.3, task 2.5.1의 패키지 세부 버전은 `rmf-packages.txt`에 있다. 세 소스는 읽기 전용 archive로 마운트했다. Docker는 `--network none`으로 실행했고 도메인 141과 LOCALHOST는 컨테이너 내부에 한정했다.

## 실행 결과

| 항목 | 판정 | 실제 결과 |
| --- | --- | --- |
| 협동3 + L1 integration 빌드 | PASS | 동일 overlay에서 12개 패키지 완료. 고정 협동3 MoveTo 인터페이스 사용. |
| integration 단위 테스트 | PASS | 19건. TF, pose 상태, motion, fleet, PoC 3 판정 포함. |
| validation 기존 검사 | PASS | `verify_l1.sh unit` 13건, `cpu` 18건 및 조건부 2건 건너뜀, `ros-tf` 1건. 단위 검사 집합에 중복이 있다. |
| 협동3 계약 검사 | PASS | backend, RMF backend, TF, Isaac 링크 테스트 26건. |
| validation 단독 관측 CLI | FAIL | `STILL_ANGULAR` import 실패. 같은 import 문이 요구하는 `STILL_LINEAR`도 단독 TF 모듈에 없다. 재현 스크립트는 실패를 종료 코드 1로 보존한다. |
| 통합 TF 모듈 + validation 관측 CLI | PASS | 건강 상태 Fake fixture 1건. 단일 전진 clock, map AMCL, 두 TF 구간과 odom, 정지 표본, lifecycle 7개 active, Fake MoveTo 발견을 확인했다. 보조 preflight 자체는 나머지 게이트가 미완료여서 의도대로 1을 반환했다. |
| PoC 1 실제 RMF Core + Fake | PASS | 이동, 취소, Action 실패, timeout, stale 5건. 성공 Fake 변위 3.000 m 및 RMF completed. 실패 주입은 이동했어도 RMF canceled. stale 중 신규 요청 Uncommissioned. 각 사례 launch 자식 3개 정상 종료. |
| 협동3 FSM/RMF + Fake | PARTIAL | 각 backend의 소환·복귀·비상정지·재개 4건씩 동작 PASS. RMF completed 3건, canceled 1건. FSM과 RMF 양쪽 종료 로그에 일부 노드 SIGINT exit -2 및 traceback이 남았다. |
| 시뮬레이션 시간 + TF + Fake | PASS | 이동 Action SUCCEEDED(4)/success=true, Fake X -15.5 → -12.512 m 및 task completed. 취소 Action CANCELED(5), fresh TF/odom 정지 및 task canceled. odom 중단과 clock pause에서 각각 취소·복구 후 재이동 completed. 실제 Nav2/실측 graph가 없는 preflight는 예상대로 차단됐다. |
| 실제 shop 지도 정적 투영 | PASS | 기존 charge_A 좌표의 자유 셀 열 110, 행 414. `graph_authorized=false`. |
| 실제 Nav2, Isaac 측위 및 주행 | BLOCKED | 두 번째 실측점과 승인된 graph/fleet/경로가 필요하다. |

## 연결과 테스트 범위

- 협동3 관제 RMF backend는 RMF task API와 task-state relay를 사용한다. 통합 adapter는 `/robot1/move_to`에 `repair_interfaces/action/MoveTo`를 보낸다. 고정 협동3 정의는 goal `x/y/yaw`, result `success`다. CPU/Fake E2E에서 해당 ROS 인터페이스의 client/server 연결을 확인했다.
- 실제 협동3 `robot.launch.py`는 robot namespace에 MoveTo 서버를 두고, 해당 서버가 같은 namespace의 `navigate_to_pose`에 map-frame goal을 전달한다. MoveTo 성공에는 Nav2 성공과 terminal alignment가 필요하다. 이 단계는 소스 계약을 확인했으며 실제 endpoint의 실행·전달·정렬은 BLOCKED다.
- AMCL이 `map → odom`, EKF가 `odom → base_link`와 `/robot1/odometry/filtered`를 담당한다. 협동3 launch와 EKF 설정의 sim time 및 TF remap을 확인했다. Fake에서는 TF와 odom의 freshness를 각각 검사했다. 실제 AMCL scan 정합, covariance 해석, lifecycle 런타임과 clock reset 복구는 미검증이다.
- `verify_l1.sh`의 `cpu`에서는 환경 opt-in 테스트가 건너뛰어지므로 ROS TF fixture와 건강 상태 fixture를 별도 실행했다. `unit`은 ROS 및 협동3 인터페이스 빌드가 필요하고, `poc1`은 호스트 격리를 자체 제공하지 않는다. `backend`는 사전 이미지 확인 뒤 격리 Docker wrapper로 위임한다. 재현 스크립트는 이미지를 로컬 ID로 고정해 전체 실행을 격리한다.
- watcher는 관측 창을 판정한다. 실제 task/activity/goal UUID 귀속, 취소 확인 전 예약·인터락, 중복·지연·유실, 재시작 중 활성 task 복구까지 보증하지 않는다. 고정 코드의 예약·인터락 및 기본 fsm 동작을 변경하지 않았다.

## 종료와 재현

PoC 1의 정상 종료와 최종 Docker 컨테이너 제거를 확인했다. FSM/RMF 노드별 정상 종료는 위 결과대로 PARTIAL이다. 실행에는 Fake 서버만 사용했다. GPU, Isaac, 실제 장비 또는 실제 MoveTo 서버를 시작하지 않았고, 가동 중인 세션의 observe-only 설정을 바꾸지 않았다. 실제 주행 graph를 생성하지 않았다.

```bash
scripts/verify_desktop_l1.sh ~/repair_rmf_ws/coop repair-rmf:jazzy
```

각 단계의 종료 코드는 `results.tsv`에, Fake Action/pose/RMF 세부 기록은 `poc1/`, `fsm/`, `rmf/`, `sim-tf/`에 있다. 앞선 두 실행은 각각 ROS Python 경로/빌드 순서 수정 및 validation 단독 호환성 진단에 사용했다. [GPU 인계](HANDOFF.md)와 [선행조건](GPU_PREREQUISITES.md)에 다음 단계의 범위를 기록했다.
