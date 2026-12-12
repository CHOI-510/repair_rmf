# L1 데스크탑 검증 인계

협동3 L1과 repair_rmf L1 integration은 고정 SHA에서 같이 빌드되고 격리 CPU/Fake 동작을 통과했다. 전체 판정은 **PARTIAL**이다. SHA, 결과, 재현 위치는 [데스크탑 보고서](DESKTOP_L1_REPORT.md)에 있다.

GPU 노트북은 [선행조건](GPU_PREREQUISITES.md)을 기준으로 준비한다. Copilot의 `GPU_HANDOFF.md`, `GPU_CHECKLIST.md`, `GPU_COMMANDS.md`는 별도 worktree에서 읽기 전용으로 검토했다. 현재 단계의 명령 범위는 환경 준비와 승인된 관측까지다. 새 실측이 확보될 때까지 graph 생성, observe-only 해제 및 이동·취소 요청은 보류한다.

GPU 관측 CLI에는 validation의 도구와 integration의 TF 모듈을 조합한다. Copilot 명령 예시의 `PYTHONPATH="$W/validation:…"`를 그대로 사용하면 현재 validation SHA에서 import 오류가 발생할 수 있다. Jazzy 및 빌드 overlay를 source하고 다음처럼 TF 모듈 경로를 명시한다. 관측 환경이 준비된 GPU 세션용 명령이며 이번 데스크탑에서는 실제 센서 대상으로 실행하지 않았다.

```bash
source /opt/ros/jazzy/setup.bash
source "$W/install/setup.bash"
source "$W/stable/scripts/env_poc.sh"
export PYTHONPATH="$W/stable:${PYTHONPATH:-}"
python3 "$W/validation/tools/l1_validation/verify_poc3.py" observe --seconds 30
python3 "$W/validation/tools/l1_validation/verify_poc3.py" preflight --seconds 15
```

두 번째 명령은 서비스를 조회하며 외부 게이트 미완료 시 1을 반환한다. 별도 schedule을 시작하는 경우 adapter의 sim-time 설정과 일치시킨다. bringup이 schedule을 기동하는 구성에서는 이미 실행 중인 schedule을 확인하고 중복을 피한다.
