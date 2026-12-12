# 인수인계

Claude가 확인한 두 SHA를 로컬 ref로 가져온 뒤 해당 SHA를 직접 넘겨 실행한다. 기존 worktree의 수정사항은 Git archive에 포함되지 않는다.

```bash
tools/integration_e2e/verify_integration.sh "$COOP_SHA" "$RMF_SHA" \
  --coop-repo ~/repair_rmf_ws/coop-l23 \
  --out "/tmp/repair-rmf-qa-${COOP_SHA:0:7}-${RMF_SHA:0:7}" \
  --docker-group
```

- D6–D10은 작업 graph, 다중 Fleet, 협상 evidence, zone-lane ack 및 dispatch executor가 붙은 SHA에서 live adapter를 연결해야 한다. 기존 독립 하네스의 결과와 함께 본체 노드 및 관제 작업 ID를 확인한다.
- D11은 본체가 제공한 `tests/control_restart_e2e.py`로 이동 중 관제 SIGKILL을 실행한다. 저장 후 송신 전, 송신 후 응답 전, 응답 후 booking 저장 전 주입점은 각각 따로 관측한다. 같은 실행에서 relay와 RMF 재시작도 분리해 판정한다.
- D12는 동일 key·동일 payload의 기존 booking 재사용, 동일 key·다른 payload의 거절, terminal 이후 같은 key 재요청을 수집한다. 실제 API 송신, booking, MoveTo 실행 횟수를 남긴다.
- `python3 tools/integration_e2e/recovery_contract.py TRACE.json`은 위 복구·중복 관측의 판정기를 독립 실행한다. JSON 최상단은 `windows`와 `duplicate`다. `windows` 키와 관측 필드는 해당 모듈을 따른다. 시계는 같은 monotonic 기준으로 기록한다. 판정기 입력에는 live 주입기에서 나온 DB 및 ROS 근거가 필요하다.
- D14와 D15가 BLOCKED면 해당 폴더의 `prerequisites.json`을 먼저 본다. Benchmark는 emitter가 붙은 본체를 사용하고 Dashboard는 선택한 RMF SHA의 시각화 도구를 사용한다. 첫 live 실행에서는 이벤트 필드와 HTTP snapshot을 확인한다.

2026-12-12 C2/C3 인계 쌍은 협동3 `cb37ff4046560c6982cda1f3d760f0499d5edb0d`와 repair_rmf `0e20cfd9ffe8c2b43773f0def47659adc2b56fc9`다. `tests/multi_robot_e2e.py`의 순차 이동과 직접 우회 요청 차단을 D7에서 재사용한다. 교차 협상과 개별 offline은 이 시험으로 판정할 수 없다.
