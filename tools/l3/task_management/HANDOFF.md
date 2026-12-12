# Codex 3 재개 기록

- 기준은 repair_rmf `564c440`, 협동3 `aadd520`이다. Task Client 단위 커밋은
  `5e13c0b`이며 현재 산출물의 최종 SHA는 아래 명령으로 확인한다.
- 실제 Core와 Fake robot1/robot2에서 자동 배정, 직접 Compose, Custom Action 성공,
  Custom Action 실패 후 취소 및 후속 이동 차단을 확인했다. run-004 종료 코드 0이다.
- 첫 실행은 Compose 허용 콜백을 추가했고, 두 번째 실행에서 상태 관측 timeout을
  로컬 WebSocket relay로 해결했다. 원본 로그 위치와 한계는 REPORT 및 metadata에 있다.
- 다음 검증 순서는 외부 취소와 정지, busy 및 연속 배정, stale/offline, 중복 및 지연 결과,
  장비 timeout과 실물 계약이다. Claude와 도메인 153 Isaac 스택 및 상태 릴레이를 연결한다.

```bash
git fetch origin agent/l3-task-management
git log -1 --format='%h %s' FETCH_HEAD
cd tools/l3/task_management
/usr/bin/python3 -m unittest -v
```

CPU 실행과 Isaac 사전 조건은 README 및 REPORT에 있다.

## 2차 CPU 검증 재개

부모 SHA `0fa3f88`, 2차 소스 커밋은 `git log -1 --format=%H`로 확인한다.
`wave2-20261212T121638-concurrent`에서 busy 자동 배정, queued 후속 실행,
외부 취소 및 Fake 정지, 지연 결과 폐기를 확인했다.
이동 실패·장비 timeout 후 작업 차단, offline 및 모의 pose dropout 뒤
다른 로봇 배정, 자동 배정·Compose 회귀 PASS를 기록했다.
Docker init 오류와 이전 10초 이동 재계획 진단은 REPORT의 반복 비교에 있다.

`duplicate`는 완료된 동일 Direct booking 재수락을 재현하며 FAIL이다.
후보별 비용은 단독 로봇 비교까지만 확인했다. 실제 pose freshness, 물리 정지,
장비 예약 복구 및 Isaac 검증은 Claude 계약에 따라 이어간다.
README의 Docker 실행에 `concurrent`, `fault`, `offline`, `stale`, `cost_robot1`,
`timeout`, `duplicate`, `regression`을 개별 지정한다.

## 3차 CPU 검증 재개

부모 SHA `3cada25`, 원장 구현 SHA `17aca59da152ddbf2e7bb8abc6e08dba0e13c8a4`.
최종 `wave3-20261212T125509-recovery` 종료 코드 0.
C는 booking 증거가 없어 보류됐고, D와 Direct 응답 유실은 재전송 없이 최초 booking을 복구했다.

- 같은 ID의 재요청은 원장과 같은 배포 scope를 사용한다. C/D의 불확실 단계는
  자동 재전송이 차단된다. 저장된 booking이나 신뢰된 상태 릴레이의 상관 라벨이
  있을 때만 상태를 확인한다.
- 다른 payload, 완료·활성·동시 재요청, 취소 및 Fake 장비 실패 뒤 동일 키,
  프로세스 재시작은 REPORT와 3차 matrix에 결과를 남겼다.
- 재개 명령은 `python3 -m unittest discover -s tools/l3/task_management -v`와
  README의 Docker `suite=recovery`다.
- 다음은 Claude 관제 진입점 및 DB 통합, Dispatcher 영구 request↔booking 매핑,
  릴레이/전체 Core 재시작, 기존 장비 정지·예약 해제 조건의 검증이다.

## 세션 종료 인수인계

- 브랜치 `agent/l3-task-management`. Worktree `~/repair_rmf_ws/worktrees/codex3`.
  기능과 검증 증거는 `1c7210e4bcf5512f28efbb198183a6cb934458b7`까지 원격에 반영됐다.
- 3차 구현 파일은 `request_ledger.py`, `task_client.py`, `verify_fake.sh`,
  `verify_recovery.py`, `test_request_ledger.py`다. 관련 운영 문서와 검토한
  3차 증거는 이 디렉터리의 `REPORT.md`, `EVENT_SCHEMA.md`, `INTEGRATION.md`,
  `README.md`, `evidence/wave3_*`에 있다.
- 최종 단위 테스트 6/6 PASS. 실제 Jazzy Core와 Fake 로봇 2대에서
  `wave3-20261212T125509-recovery`의 32개 하위 실행 및 기존 자동 배정·Compose
  회귀 PASS. C는 재전송 없이 보류했고, D와 Direct 응답 유실은 상태 라벨로 복구했다.
- 미완료 항목은 운영 DB의 요청·작업 매핑 통합, 전체 Core/릴레이 재시작 복구,
  실제 장비 예약 해제와 Isaac 검증이다. 후보별 비용은 PARTIAL이고 원장을
  거치지 않은 동일 Direct ID 재전송은 기존 FAIL이다.
- 다음 단계는 `INTEGRATION.md`의 Claude 적용 계약에 따라 관제 진입점과
  영속 DB를 연결하고 격리 환경에서 회귀를 재실행하는 것이다.
  이 종료 인수인계 커밋의 push는 사용자 확인을 기다린다.

```bash
cd ~/repair_rmf_ws/worktrees/codex3
PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m unittest discover -s tools/l3/task_management -v
git rev-list --left-right --count origin/agent/l3-task-management...HEAD
```

실제 RMF 실행은 `README.md`의 Docker 명령에 `suite=recovery`, `suite=regression`
또는 `suite=concurrent`를 지정한다.
