#!/usr/bin/env bash
# 스택 up + 관측 컨테이너가 뜬 상태에서: Isaac 을 8초 일시정지(SIGSTOP)하고 재개한다. 이동 명령 없음.
# 사용: pause_test.sh <로그 디렉터리 (isaac.pid, fleet.jsonl 이 있는 곳)>
set -euo pipefail
L=$1; P=$(cat "$L/isaac.pid")
docker exec repair-rmf-observe bash -c 'source /opt/ros/jazzy/setup.bash; source /rmfc/install/setup.bash; source /rmf/scripts/env_poc.sh; timeout 40 python3 -u /rmf/tools/observe/control_tf.py 30' > "$L/control_tf.log" 2>&1 &
sleep 10
trap 'kill -CONT -- -"$P"' EXIT
echo "pause $(date +%s.%N)"; kill -STOP -- -"$P"; sleep 8; kill -CONT -- -"$P"; echo "resume $(date +%s.%N)"
trap - EXIT
wait
grep -E 'TF_POSE|POSE_STATUS|REGISTERED' "$L/adapter.log" | cut -c1-200
grep ' control ' "$L/control_tf.log"
python3 - "$L/fleet.jsonl" <<'PY'
import json, sys
last = None
for line in open(sys.argv[1]):
    r = json.loads(line)
    if r['status'] != last:
        last = r['status']
        print(r['wall'], 'fleet_state status', last, r['x'], r['y'])
PY
