# L1 재개 기록

fetch 확인 기준은 repair_rmf 564c440, 협동3 feat-26-rmf-level1 aadd520.

Task A 재검증 완료. 최신 PoC 1 E2E 5/5, 전체 단위 13/13,
FSM/RMF Fake 통합 8/8 PASS. PoC 3 Fake ROS 관측·보고 회귀 1/1 PASS.
이동·취소 자동화 및 나머지 장애 검증은 REPORT.md 참조.

재개: Jazzy, RMF 및 협동3 install overlay를 source한 뒤
`tools/l1_validation/verify_l1.sh unit` 및
`tools/l1_validation/verify_l1.sh poc1 --case all --evidence /tmp/l1-poc1`.
캐시 이미지가 있는 경우 `tools/l1_validation/verify_l1.sh backend <feature-checkout> /tmp/l1-backend`.

Task B. CPU TF fault 회귀 및 robot1 시계·TF·odom 관측 도구 추가. 격리 DDS의 실제 tf2 frame 및 robot1/robot2 테스트 1 PASS. Task C 관측과 JSON 요약 완료. 이동·취소 자동화와 Task D 통합 장애 검증 미완료. 재개 명령 및 조건은 README.md와 REPORT.md 참조.

PoC 3 관측 회귀 재현 명령은 저장소 루트에서 실행한다.

```bash
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD:/rmf:ro" --entrypoint bash repair-rmf:jazzy -c '
source /opt/ros/jazzy/setup.bash
cd /rmf
source scripts/env_poc.sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="/rmf:${PYTHONPATH:-}" L1_POC3_FAKE=1
python3 -m pytest -q -p no:cacheprovider tools/l1_validation/tests/test_poc3_observe.py
'
```

## 3차 재개

도메인 151에서 실제 RMF harness 2 PASS, 기존 단위 10 PASS, 관측 CLI 1 PASS.
새 검증 기준 및 미검증 항목은 [REPORT](REPORT.md), 본체 연동은
[INTEGRATION](INTEGRATION.md), 공용 GPU 절차는 [GPU_CHECKLIST](GPU_CHECKLIST.md).

```bash
runtime=$(mktemp -d /tmp/l1-recovery.XXXXXX)
mkdir "$runtime/coop" "$runtime/evidence"
git -C ~/3rd_project_ws/src/repair_project archive aadd520 | tar -xf - -C "$runtime/coop"
tools/l1_validation/run_fault_recovery.sh "$runtime/coop" "$runtime/evidence"
```

위 Fake 관측 재현 명령의 `export`에 `ROS_DOMAIN_ID=151`을 추가하면 3차 실행과 일치한다.
Claude 안정화 SHA가 도착하면 별도 archive를 만들고 기준 SHA와 결과를 남긴다.

## 최종 안정판 GPU 인계

고정 입력은 repair_rmf `3a42bcb`, 협동3 `5a53689`, 계약 `aa9d042`.
GPU는 서로 다른 ROS 환경을 섞지 말고 [GPU_CHECKLIST](GPU_CHECKLIST.md)의
최종 절에 따라 도메인 141로 시작한다. 최신 CPU 결과는 11 PASS이고
실제 shop map의 charge_A 단독 입력은 의도한 대로 차단됐다.
두 번째 지점과 양방향 경로 확인 전에는 graph를 만들거나 관측 전용을 해제하지 않는다.

명령 판정은 안정판 `scripts/poc3.py`, 진단은 검증 브랜치 `verify_poc3.py observe/report`.
재검증은 안정 ROS overlay에서 `L1_POC3_FAKE=1 L1_HEALTHY_PREFLIGHT=1`과
`scripts/env_poc.sh`를 적용한 격리 컨테이너에서 두 저장소의
`test_prepare_graph.py`, `test_poc3_observe.py`, 안정판 `tests/test_poc3.py`를 실행한다.

## PoC 3 좌표 및 주행 재개

주행은 BLOCKED. charge_A 단일 실측만 확인했으며 `fake.graph.yaml`의
test_goal을 옮겨 쓰지 않는다. [GPU_CHECKLIST](GPU_CHECKLIST.md)의
2절에 따라 두 번째 지점과 scene/map 변환을 근거와 함께 확보한다.
`prepare_graph.py --inspect`로 기존 측정만 투영할 수 있다.
안정판 준비 명령은 `aa9d042`를 체크아웃한다. 검사 결과는
[REPORT](REPORT.md)의 주행 준비 보강 절 참조.

초기 자세와 재시작 후 자세는 별도 preflight JSONL로 저장한다.
안정판 watch와 관제의 동일 booking/activity/goal 증거를 묶어 이동·취소를 판정한다.
pose/odom 정지의 단일 표본으로 후속 이동을 승인하지 않는다.

## 종료 인계

검증 기준은 `1ba24d2`이며 종료 변경은 문서에만 적용했다. 이 세션이
시작한 테스트와 백그라운드 프로세스가 남아 있지 않음을 확인했다.
다음 세션은 [GPU_CHECKLIST](GPU_CHECKLIST.md)의 좌표 취득·검증부터 재개한다.
두 번째 실측 waypoint와 경로 검토 전에는 graph를 생성하거나 관측 전용을
해제하지 않는다. 진단·판정 명령은 체크리스트와 위 재현 절차를 따른다.
