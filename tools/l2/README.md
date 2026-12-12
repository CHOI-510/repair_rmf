# Level 2 CPU/Fake PoC

기존 Jazzy + Open-RMF 컨테이너를 `--network none`으로 실행한다. 공유 ROS 환경에 연결하지 않는다. 기존 `docker/Dockerfile`과 `docs/LEVEL1_HANDOFF.md`의 협동3 Fake 및 repair_rmf 빌드 절차를 사용한다. 컨테이너에서 Jazzy와 두 overlay를 source한 뒤 저장소 루트에서 실행한다.

```bash
source scripts/env_poc.sh
export PYTHONPATH="$PWD:${PYTHONPATH:-}"
python3 tools/l2/verify.py --evidence "$(mktemp -d /tmp/l2.XXXXXX)"
```

정상 및 오류 시 검증기가 자식 launch를 종료한다. Ctrl+C로 중단할 수 있다. 작업 결과와 원본 로그는 지정한 임시 폴더에 남는다.

`disjoint_edges`는 각 로봇이 자신의 시작점에서 3 m 떨어진 대기점으로 이동하는 시나리오다. 기존 Fake는 직선 보간하므로 이 시나리오는 단일 직선 구간만 사용한다. 교차로, 양방향 병목, spur, 우회 구간은 후속 fixture이며 현장 동선이 아니다.
