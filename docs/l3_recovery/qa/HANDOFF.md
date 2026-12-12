# D7 · D11 재현과 인계

기준 원격 브랜치 `origin/agent/l23-integration`, QA 브랜치 `agent/l23-d7-d11-recovery-qa`. [검사 결과](REPORT.md)

## 재현

협동3 `4bd9bc195262c7e99df352f561a054017c4489a4` 체크아웃을 읽기 전용으로 사용한다. 아래 스크립트가 새 `/tmp/repair-rmf-d7-d11.*` 경로와 전체 증거 JSON을 출력한다. 재현 테스트의 알려진 결함은 assertion 실패로 남아 있으므로 이 기준 커밋에서는 종료 코드 1이 예상된다.

```bash
git -C /home/eunjeong/repair_rmf_ws/coop-l23 rev-parse HEAD
bash tests/recovery_qa/run.sh /home/eunjeong/repair_rmf_ws/coop-l23
```

기존 원장·잠금·소유권 회귀 검사 재현

```bash
coop=/home/eunjeong/repair_rmf_ws/coop-l23
out=$(mktemp -d /tmp/repair-rmf-d7-d11-regression.XXXXXXXX)
docker run --rm --network none --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$coop,dst=/coop,readonly" \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" \
  --mount "type=bind,src=$out,dst=/out" \
  -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/repo \
  -e ROS_DOMAIN_ID=141 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  -w /out repair-rmf:jazzy python3 -m pytest -p no:cacheprovider \
  --basetemp=/out/pytest -q /coop/repair_control/test/test_rmf_ledger.py \
  /coop/repair_control/test/test_equipment_locks.py /repo/tests/test_ownership.py
```

## 패치 지점

1. 협동3 `ScenarioRunner._finish`와 `RepairDB.abort_unfinished`의 복구 계약을 조정한다. 작업의 최종 성공 근거를 영속화하고, 재시작 시 근거 없는 작업만 CANCELED 처리한다. RMF 이동 완료만으로 전체 정비 작업의 성공을 추론하면 안 된다.
2. 협동3 `RmfBackend._confirm_stop`과 `_release`에서 완료 Booking과 취소 Booking을 구분한다. 최신 pose와 위치·예약을 대조하고, 해제는 종결 및 정지 확인 뒤에 기록한다. 종결된 원장 행의 목적지 역시 현재 위치의 단독 근거로 사용하면 안 된다.
3. 협동3 `EquipmentManager._restore_locks`에서 기존 장비 목표를 식별하고 취소·종결 여부를 재조회한다. 서버 결과가 불명확한 동안 잠금을 유지한다.
4. D7에서 독립 경로의 동시 출발을 요구하면 협동3 `Reservations.start_transit`의 fleet 단일 transit과 `repair_rmf/adapter.py`의 `RobotUnit.navigate`에 있는 `allow_concurrent_motion` 가드를 함께 검토해야 한다. adapter에는 기본값 false와 opt-in이 이미 있다. 먼저 경로 충돌 및 잠긴 구역 보호를 보존하는 동시성 계약을 정하고, 격리된 두 직선과 경로가 겹치는 경우를 모두 검증한다. 이 작업에서 adapter 변경이 필요하다는 결론은 내리지 않았다.
