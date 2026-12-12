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
