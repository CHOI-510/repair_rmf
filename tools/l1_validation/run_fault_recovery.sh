#!/usr/bin/env bash
# Build a disposable overlay for domain 151 without modifying either checkout.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
coop=$(realpath "${1:?pass a read-only checkout or archived 협동3 source}")
out=$(realpath "${2:?pass an existing evidence directory outside the repository}")
docker run --rm --network none --pull never --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$repo:/rmf:ro" -v "$coop:/coop:ro" -v "$out:/out" \
  --entrypoint bash repair-rmf:jazzy -c '
set -eo pipefail
source /opt/ros/jazzy/setup.bash
mkdir /tmp/rmf
cp -r /rmf/{config,launch,repair_rmf,resource,package.xml,setup.cfg,setup.py} /tmp/rmf/
sed -i s/141/151/g /tmp/rmf/launch/poc1.launch.py
colcon --log-base /tmp/log build --base-paths /coop /tmp/rmf --build-base /tmp/build --install-base /tmp/install >/out/build.log 2>&1
source /tmp/install/setup.bash
source /rmf/scripts/env_poc.sh
export ROS_DOMAIN_ID=151 PYTHONDONTWRITEBYTECODE=1 L1_FAKE_ISOLATED=1
python3 /rmf/tools/l1_validation/fault_recovery.py --evidence /out
'
