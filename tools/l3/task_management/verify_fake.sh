#!/usr/bin/env bash
set -euo pipefail
[[ ${ROS_DOMAIN_ID:-} == 153 && ${ROS_AUTOMATIC_DISCOVERY_RANGE:-} == LOCALHOST ]]
tool_dir=$(cd "$(dirname "$0")" && pwd)
out=${1:?Provide a new evidence directory}
suite=${2:-regression}
case "$suite" in
    regression|concurrent|fault|offline|stale|cost_robot1|timeout|duplicate|recovery) ;;
    *) echo "Unknown suite: $suite" >&2; exit 2 ;;
esac
mkdir "$out"
cd "$out"
out=$PWD
pids=()
trap 'if (( ${#pids[@]} )); then kill "${pids[@]}" 2>/dev/null || true; wait "${pids[@]}" 2>/dev/null || true; fi' EXIT
if [[ -n $(timeout 8 ros2 node list --no-daemon) ]]; then
    echo 'Domain 153 already has ROS nodes' >&2
    exit 1
fi
ros2 run rmf_traffic_ros2 rmf_traffic_schedule >"$out/schedule.log" 2>&1 & pids+=("$!")
ros2 run rmf_task_ros2 rmf_task_dispatcher >"$out/dispatcher.log" 2>&1 & pids+=("$!")
fixture_args=()
case "$suite" in
    concurrent) fixture_args=(--move-seconds 5 --slow-task busy --slow-seconds 9 --late-move-result) ;;
    recovery) fixture_args=(--move-seconds 4) ;;
    fault) fixture_args=(--fail-move robot1) ;;
    offline) fixture_args=(--offline robot1) ;;
    stale) fixture_args=(--stale robot1) ;;
    cost_robot1) fixture_args=(--offline robot2) ;;
esac
python3 -u "$tool_dir/fake_fleet.py" "${fixture_args[@]}" >"$out/fleet.log" 2>&1 & pids+=("$!")
for (( i=0; i<60; i++ )); do
    if [[ $(grep -c fixture_ready "$out/fleet.log" || true) == 2 ]]; then break; fi
    kill -0 "${pids[-1]}"
    sleep 0.2
done
[[ $(grep -c fixture_ready "$out/fleet.log" || true) == 2 ]]
if [[ $suite == recovery ]]; then
    python3 "$tool_dir/verify_recovery.py" "$out"
    exit
fi
if [[ $suite != regression ]]; then
    python3 "$tool_dir/scenarios.py" "$out" "$suite"
    exit
fi
run() {
    local scenario=$1
    shift
    python3 "$tool_dir/task_client.py" --send --environment fake --robot-count 2 --timeout 18 \
        --run-id "$(basename "$out")" --source-sha "${L3_SOURCE_SHA:-}" \
        --scenario "$scenario" "$@" >"$out/$scenario.json" 2>"$out/$scenario.stderr"
}
code=0
run dispatch service || code=1
run compose --fleet l3_fake --robot robot2 --fake-action success service charge_B || code=1
run custom_failure --fleet l3_fake --robot robot2 --fake-action failure service charge_B || true
python3 - "$out" <<'CHECK'
import json
from pathlib import Path
import sys

out = Path(sys.argv[1])
result = json.loads((out / 'custom_failure.json').read_text())
assert result['outcome'] == 'canceled', result['outcome']
task = result['response']['state']['booking']['id']
events = [json.loads(line) for line in (out / 'fleet.log').read_text().splitlines()
          if line.startswith('{')]
observed = [event['event_type'] for event in events if event['task_id'] == task]
assert observed == ['fixture_move_start', 'fixture_move_finish',
                    'fixture_action_start', 'fixture_fault', 'fixture_cancel_ack'], observed
CHECK
exit "$code"
