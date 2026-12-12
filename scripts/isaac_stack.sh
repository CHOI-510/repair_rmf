#!/usr/bin/env bash
# PoC 2/3 용 robot1 Isaac + Nav2 스택. 자신이 띄운 프로세스 그룹만 종료한다.
# 사용: isaac_stack.sh up|down|status <런타임 디렉터리> <협동3 install> <로그 디렉터리> [run_sim 추가 인자]
set -euo pipefail
cmd=$1; src=$(realpath "$2"); inst=$(realpath "$3"); mkdir -p "$4"; logs=$(realpath "$4"); shift 4
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
start() { local name=$1; shift; setsid "$@" > "$logs/$name.log" 2>&1 < /dev/null & echo $! > "$logs/$name.pid"; }
stop() {
  local f="$logs/$1.pid" p; [ -f "$f" ] || return 0; p=$(cat "$f")
  kill -INT -- "-$p" 2>/dev/null || true
  for _ in $(seq 30); do kill -0 -- "-$p" 2>/dev/null || break; sleep 1; done
  kill -KILL -- "-$p" 2>/dev/null || true; rm -f "$f"
}
case $cmd in
  up)
    start isaac env PYTHONUNBUFFERED=1 ROS_DOMAIN_ID=141 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ISAAC_LOG_PATH="$logs/run_sim.log" \
      "$src/isaacpjt/repair_shop/run_isaac.sh" --headless --robots robot1 "$@"
    for _ in $(seq 180); do
      grep -q '\[run_sim\] 로봇' "$logs/isaac.log" && break
      kill -0 "$(cat "$logs/isaac.pid")" 2>/dev/null || { echo "Isaac 종료됨" >&2; exit 1; }
      sleep 2
    done
    grep -q '\[run_sim\] 로봇' "$logs/isaac.log" || { echo "Isaac 준비 timeout" >&2; exit 1; }
    start nav2 bash -c "source /opt/ros/jazzy/setup.bash; source '$inst/setup.bash'; source '$here/env_poc.sh'; exec ros2 launch repair_bringup pc_a.launch.py robots:=robot1 fake_manip:=true"
    echo "started: $logs" ;;
  down) stop nav2; stop isaac ;;
  status) for n in isaac nav2; do [ -f "$logs/$n.pid" ] && kill -0 "$(cat "$logs/$n.pid")" 2>/dev/null && echo "$n up" || echo "$n down"; done ;;
esac
