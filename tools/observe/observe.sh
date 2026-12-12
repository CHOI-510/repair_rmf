set -eo pipefail
source /opt/ros/jazzy/setup.bash; source /rmfc/install/setup.bash; source /rmf/scripts/env_poc.sh
ros2 run rmf_traffic_ros2 rmf_traffic_schedule > /out/schedule.log 2>&1 &
python3 /fleet_ws.py > /out/ws.log 2>&1 &
sleep 2
ros2 run repair_rmf adapter --ros-args -p graph_file:=/rmf/config/fake.graph.yaml -p fleet_file:=/rmf/config/fake.fleet.yaml -p pose_source:=tf -p observe_only:=true -p server_uri:=ws://127.0.0.1:7879/_internal > /out/adapter.log 2>&1 &
sleep 120
