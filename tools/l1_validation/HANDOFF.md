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
