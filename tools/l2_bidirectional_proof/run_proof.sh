#!/usr/bin/env bash
set -euo pipefail
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
trials=${1:-3}
out=${2:-/tmp/l2_bidir_out}
mkdir -p "$out"
rm -f "$out/results.csv"

for t in $(seq 1 "$trials"); do
  docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$dir:/proof:ro" -v "$out:/out" --entrypoint bash repair-rmf:jazzy -c "
  set -eo pipefail
  source /opt/ros/jazzy/setup.bash
  export ROS_DOMAIN_ID=157
  export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
  export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
  unset ROS_STATIC_PEERS ROS_DISCOVERY_SERVER ROS_LOCALHOST_ONLY \
    FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE CYCLONEDDS_URI

  ros2 run rmf_traffic_ros2 rmf_traffic_schedule >/out/schedule_${t}.log 2>&1 &
  sched_pid=\$!
  trap 'kill \$sched_pid 2>/dev/null || true; wait \$sched_pid 2>/dev/null || true' EXIT

  sleep 1.5
  python3 -u /proof/proof.py $t /out >/out/proof_${t}.log 2>&1
  "
  tail -n 25 "$out/proof_${t}.log"
done
echo "=== results.csv ==="
cat "$out/results.csv"
