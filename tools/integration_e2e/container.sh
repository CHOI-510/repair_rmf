#!/usr/bin/env bash
set -eo pipefail
jobs=$1
shift
export HOME=/tmp/e2e-home ROS_LOG_DIR=/out/ros-logs PYTHONDONTWRITEBYTECODE=1
mkdir -p "$HOME" "$ROS_LOG_DIR" /tmp/e2e
cd /tmp/e2e
source /opt/ros/jazzy/setup.bash
source /rmf/scripts/env_poc.sh
export ROS_DOMAIN_ID=156 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS2CLI_DISABLE_DAEMON=1
unset ROS_STATIC_PEERS ROS_DISCOVERY_SERVER ROS_LOCALHOST_ONLY FASTDDS_DEFAULT_PROFILES_FILE CYCLONEDDS_URI
export CMAKE_BUILD_PARALLEL_LEVEL="$jobs" MAKEFLAGS="-j$jobs"
python3 /qa/adapt_domain.py /rmf /tmp/e2e/rmf /out/domain-adaptations.json
if timeout --kill-after=15 900 colcon --log-base /out/colcon build --base-paths /coop /tmp/e2e/rmf \
    --build-base /tmp/e2e/build --install-base /tmp/e2e/install \
    --executor sequential > /out/build.log 2>&1; then
    echo PASS > /out/build.status
else
    echo FAIL > /out/build.status
    exit 1
fi
source /tmp/e2e/install/setup.bash
exec python3 /qa/scenarios.py "$@"
