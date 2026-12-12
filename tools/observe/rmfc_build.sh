set -eo pipefail
source /opt/ros/jazzy/setup.bash
colcon --log-base /out/log build --base-paths /coop /rmf --packages-up-to repair_rmf repair_control --build-base /out/build --install-base /out/install 2>&1 | tail -4
source /out/install/setup.bash
cd /rmf && PYTHONPATH=/rmf:$PYTHONPATH python3 -m pytest -q -p no:cacheprovider tests/test_motion.py tests/test_tf_pose.py tests/test_fleet_profile.py tests/test_pose_status.py 2>&1 | tail -4
