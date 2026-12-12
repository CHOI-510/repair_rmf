#!/usr/bin/env bash
set -euo pipefail
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export ROS_DOMAIN_ID=141
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
unset ROS_STATIC_PEERS ROS_DISCOVERY_SERVER ROS_LOCALHOST_ONLY \
  FASTRTPS_DEFAULT_PROFILES_FILE FASTDDS_DEFAULT_PROFILES_FILE CYCLONEDDS_URI
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/repair-rmf-$(id -u)-domain141.lock"
flock -n 9 || { printf 'PoC 1 verifier already holds the domain 141 lock.\n' >&2; exit 1; }
if clock_probe=$(timeout 8 ros2 topic info /clock --no-daemon 2>&1); then
  printf 'Existing /clock found in domain 141. Inspect the owning session first.\n' >&2
  exit 1
elif ! grep -Fq "Unknown topic '/clock'" <<< "$clock_probe"; then
  printf '%s\n' "$clock_probe" >&2
  exit 1
fi
nodes=$(timeout 8 ros2 node list --no-daemon)
if grep -Eq '^/(robot1/|repair_fleet_adapter|repair_rmf_bridge|rmf_traffic_schedule)' <<< "$nodes"; then
  printf 'Domain 141 already contains a robot1 or RMF session:\n%s\n' "$nodes" >&2
  exit 1
fi
exec /usr/bin/python3 -u "$repo/tests/poc1_e2e.py" "$@"
