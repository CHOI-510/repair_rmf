# 협동3 RMF 통합 CPU/Fake QA

`aa9d042:docs/INTEGRATION_PLAN.md`의 D1–D15를 두 저장소의 고정 커밋으로 실행한다. 호스트에 두 Git 저장소와 기존 `repair-rmf:jazzy` 이미지가 필요하다.

```bash
tools/integration_e2e/verify_integration.sh 5a53689 3a42bcb \
  --coop-repo ~/repair_rmf_ws/coop \
  --out /tmp/repair-rmf-qa-l1
```

- 기존 Docker 그룹이 로그인 세션에 반영되지 않았으면 `--docker-group`을 추가한다. 이 옵션은 `sg docker`로 기존 그룹을 사용한다.
- `--scenario D2 --scenario D5`처럼 선택 실행할 수 있다. 기본은 D1–D15다. 결과 경로는 실행마다 새 디렉터리를 사용한다.
- `--rmf-repo`는 QA worktree 이외의 Git 저장소에서 RMF SHA를 읽을 때 사용한다. 기본 이미지는 `--image`로 바꿀 수 있으며 로컬 이미지 ID를 고정한다. 실행 전 CPU 사용률이 계속 90% 이상이면 실행을 미룬다.
- 종료 코드 `0`은 선택된 시험 전체 PASS, `1`은 하나 이상의 FAIL, `2`는 PARTIAL, BLOCKED 또는 환경 실패가 있는 실행이다.

## 격리와 증거

Git archive로 각 커밋의 추적 파일만 내보낸다. `verify_control_backend.sh`, `verify_sim_tf.sh`, `verify_poc1.sh`가 호출하던 Python 시험기를 같은 컨테이너에서 순차로 실행한다. 컨테이너는 `--network none`, private IPC, ROS 도메인 156과 LOCALHOST discovery를 사용한다. 기존 검증 코드의 141 도메인 비교와 Dashboard의 155 설정은 임시 복사본에서 156으로 바꾸고 변경한 상대 경로를 기록한다. 빌드는 컨테이너 내부에서 순차로 실행한다. 각 시나리오가 자신의 Fake 노드, DB와 RMF schedule을 띄운다. 하네스별 timeout과 컨테이너 ID 기반 정리가 적용된다.

`manifest.json`은 두 SHA, config Git 객체, 이미지 ID, DDS 설정, 하네스 SHA-256과 실행 시간을 기록한다. `results.json`과 `results.md`에서 시나리오별 판정과 증거 위치를 확인할 수 있다. 각 시나리오의 `commands.jsonl`에 명령별 종료 코드, 제한 시간과 실행 시간을 남긴다. 빌드, ROS, SQLite와 관측 로그는 지정한 증거 디렉터리에 저장된다.

## D 시나리오

| ID | 실행·판정 범위 |
|---|---|
| D1 | `test.sh --smoke`와 SQLite, 관제 상태에서 T001 SUCCESS 및 충전소 외 예약 해제 확인 |
| D2 | 기존 FSM/RMF 관제 하네스 재사용. 이동 2회, 정지, 재개와 MoveTo 송신자 확인 |
| D3 | 기존 sim TF 하네스와 PoC 3 판정기로 clock, TF, odom, stale, 취소·복구 확인 |
| D4 | 기존 PoC 1 하네스로 Fleet 단독 성공·취소·실패·timeout·stale 및 자식 정상 종료 확인 |
| D5 | Fake graph에서 관제 `/work/request`와 `/work/cancel` 실행. 목적지 예약, 원래 MoveTo와 booking의 취소, 예약 해제 및 복귀 확인 |
| D6–D10 | graph, 다중 Fleet, 협상, 장비 인터락, dispatch 선행 조건 기록. D7은 본체 두 로봇 하네스가 포함된 SHA에서 순차 이동·우회 요청 차단·정지·재개를 실행. D9는 인터락 단위 시험 재사용 |
| D11 | 원장 단위 시험 및 SHA에 포함된 관제 재시작 하네스 재사용. 세 crash window와 relay/RMF 재시작은 별도 관측 필요 |
| D12 | 원장 단위 시험 재사용. 실제 DDS의 중복 요청과 terminal 이후 재요청은 live 관측 필요 |
| D13 | 양쪽 단일 로봇 모드에서 실제 MoveTo 송신자를 기록. 다중 로봇·세대별 배타성은 별도 관측 필요 |
| D14 | 조건이 갖춰지면 실제 Fake 작업 이벤트의 task·booking·activity·MoveTo UUID 연결과 단일 terminal 확인 후 기존 집계 도구 실행 |
| D15 | 시각화 도구가 포함된 SHA에서 실제 관제/RMF booking과 loopback HTTP Dashboard의 취소 상태 및 pose freshness 대조 |

D6–D10, D14–D15의 소스 선행 조건은 탐색용이다. 기능이 실행 중에 활성화됐다는 판정은 ROS 관측과 실제 작업 증거에서 내린다. 독립 도구나 단위 시험 결과는 본체 E2E 판정에 보조 증거로 남긴다. D5 graph 좌표는 협동3 Fake 설정으로 한정한다. D5의 관제 시작 래퍼는 기존 `RmfIo.ready()`와 pose를 읽어 DDS 매칭 완료를 관측한다. 작업과 취소는 기존 ROS 서비스를 호출한다.

PASS는 정의된 시나리오 범위의 검증 완료, PARTIAL은 본체 live 검증 범위 일부 통과, BLOCKED는 선행 조건이나 본체 live 근거 부족, FAIL은 실행된 단언이나 명령 실패다.
