#!/usr/bin/env bash
set -euo pipefail
dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
out=${1:-/tmp/negotiation_repro_out}
mkdir -p "$out"

docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$dir:/repro:ro" -v "$out:/out" --entrypoint bash repair-rmf:jazzy -c '
set -eo pipefail
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=157
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
unset ROS_STATIC_PEERS ROS_DISCOVERY_SERVER ROS_LOCALHOST_ONLY \
  FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE CYCLONEDDS_URI

ros2 run rmf_traffic_ros2 rmf_traffic_schedule >/out/schedule.log 2>&1 &
sched_pid=$!
trap "kill $sched_pid 2>/dev/null || true; wait $sched_pid 2>/dev/null || true" EXIT

sleep 1.5
python3 -u /repro/repro.py /out/repro_evidence.json >/out/repro.log 2>&1
'
cat "$out/repro.log"
