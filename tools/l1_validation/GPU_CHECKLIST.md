# PoC 3 공용 GPU 체크리스트

3차 CPU/Fake 기준은 repair_rmf `564c440`, 검증 브랜치 시작점 `f92cda7`,
협동3 `aadd520`이다. 실행할 본체 SHA는 Claude 안정화 커밋 수령 후 별도로 기록한다.

1. **준비**. 두 저장소를 독립 경로에 두고 각 SHA와 Nav2 설정, fleet/graph 파일을 기록한다.
   Isaac과 robot1 Nav2 기동은 [세션 기록](../../docs/SESSION_2026-12-12.md)의 PoC 2 절차를 따른다.
   도메인 151에서 해당 기동 명령은 검증 필요. 실제 장비는 제외한다.
2. **환경**. 브리지·Nav2·RMF·관측 셸이 모두 도메인 151, LOCALHOST 및 동일 Fast DDS
   loopback 프로필을 쓰도록 확인한다. `env_poc.sh`가 141을 설정하므로 이후에 151을 지정한다.
3. **측위**. clock publisher 1개와 전진, Nav2 lifecycle active, map→base_link,
   filtered odom, RViz/지도 초기 자세 및 정지 상태를 확인한다.
4. **관측 등록**. RMF를 observe_only로 올리고 robot1 등록과 online을 확인한다.
   TF 순간 stale은 JSONL의 clock 진행, TF stamp/age, odom wall/sim age와 같은 구간의
   어댑터 TF_POSE 전환 로그를 대조한다. 현재 원인 미확정.
5. **이동 직전**. 실제 지도와 waypoint 좌표/yaw, fleet/graph, 경로, 허용 오차,
   MoveTo 서버, 활성 task/goal 부재, 관제 명령 소유권·예약을 모두 확인한다.
   전체 게이트의 도구 연동은 미완료. move/cancel CLI는 현재 명령을 발행하지 않는다.
6. **정상 이동 시험**. 위 게이트와 검증된 명령 경로 준비 뒤 명시된 robot1/waypoint에 한 건만 요청한다.
   task 수락, activity 및 goal UUID, map pose 변화, SUCCEEDED/true, 위치·방향 오차,
   RMF completed를 대조한다. 실제 명령 발행 경로는 검증 필요.
7. **취소 시험**. 이동 중 동일 task를 취소하고 ACK, 동일 task/goal 종결, 후속 goal 부재,
   TF·odom의 fresh 정지 구간 및 예약 전이를 확인한다. 실제 취소 명령 경로는 검증 필요.
8. **중단과 복구**. 불명확하면 신규 intake 차단 및 예약 유지. clock reset이면 Nav2
   재시작 후 재측위하고 clock/TF/odom 및 기존 task/goal을 다시 대조한다.
9. **FSM 복귀와 정리**. 동일 task/goal 종결, 정지 및 예약 정합을 확인한 뒤 해당 RMF와
   관제를 내리고 `move_backend:=fsm`으로 관제를 재시작한다. 시험에서 소유한 컨테이너와
   프로세스만 종료한다. 불명확한 상태에서 자동 fallback 금지.

관측 및 저장. 아래 명령은 Fake 센서 환경에서 검증했다. Isaac 연결은 검증 필요.

```bash
source /opt/ros/jazzy/setup.bash
source scripts/env_poc.sh
export ROS_DOMAIN_ID=151 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD:${PYTHONPATH:-}"
runtime=$(mktemp -d /tmp/poc3.XXXXXX)
python3 tools/l1_validation/verify_poc3.py observe --seconds 30 > "$runtime/robot1.jsonl"
python3 tools/l1_validation/verify_poc3.py report --trace "$runtime/robot1.jsonl" > "$runtime/report.json"
python3 tools/l1_validation/verify_poc3.py preflight --seconds 10 > "$runtime/preflight.jsonl"
```

preflight 종료 코드 1은 미완료 판정이다. RMF 이벤트, Action 결과 및 pose/odom,
예약 전이를 시간과 함께 runtime에 저장한다. Git에는 검토한 요약만 기록한다.
