"""Verify the observer against synthetic, local ROS 155 telemetry."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen


def main():
    os.environ["ROS_DOMAIN_ID"] = "155"
    os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
    os.environ.pop("ROS_LOCALHOST_ONLY", None)
    for name in ("ROS_STATIC_PEERS", "ROS_DISCOVERY_SERVER", "CYCLONEDDS_URI",
                 "FASTRTPS_DEFAULT_PROFILES_FILE", "FASTDDS_DEFAULT_PROFILES_FILE"):
        if os.environ.get(name):
            raise RuntimeError(f"unexpected DDS override: {name}")

    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from rmf_fleet_msgs.msg import FleetState, LaneStates, Location, RobotState
    from std_msgs.msg import String

    # Refuse an already bound standard DDS discovery multicast socket.
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.bind(("0.0.0.0", 7400 + 250*155))
    finally:
        probe.close()
    rclpy.init(args=[])
    node = rclpy.create_node("repair_viz_smoke_source")
    process = None
    try:
        time.sleep(.4)
        if any(name != node.get_name() for name, _ in node.get_node_names_and_namespaces()):
            raise RuntimeError("domain 155 already has ROS participants")
        path = Path(__file__).resolve().parents[1] / "serve.py"
        process = subprocess.Popen([sys.executable, str(path), "--port", "0", "--mode", "live-fake",
                                    "--backend", "rmf", "--pose-topic", "robot2=/cell_b/robot2/amcl_pose"], stdout=subprocess.PIPE, text=True)
        url = process.stdout.readline().strip().split(" · ")[-1]
        assert url.startswith("http://127.0.0.1:")
        robot1 = node.create_publisher(PoseWithCovarianceStamped, "/robot1/amcl_pose", 10)
        robot2 = node.create_publisher(PoseWithCovarianceStamped, "/cell_b/robot2/amcl_pose", 10)
        fleet = node.create_publisher(FleetState, "/fleet_states", 10)
        qos = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        lanes = node.create_publisher(LaneStates, "/lane_states", qos)
        task = node.create_publisher(String, "/repair_rmf/task_states", qos)

        def snapshot():
            with urlopen(url + "/api/state", timeout=2) as response:
                return json.load(response)

        def wait_for(check):
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                if check():
                    return
                time.sleep(.1)
            raise AssertionError(f"expected telemetry transition timed out: {snapshot()}")

        publishers = [robot1, robot2, fleet, lanes, task]
        wait_for(lambda: all(pub.get_subscription_count() == 1 for pub in publishers))
        time.sleep(.3)
        for step in range(2):
            for pub, y in [(robot1, -7.7), (robot2, -7.1)]:
                msg = PoseWithCovarianceStamped()
                msg.header.frame_id = "map"
                msg.header.stamp = node.get_clock().now().to_msg()
                msg.pose.pose.position.x = -15.5 + step
                msg.pose.pose.position.y = y
                msg.pose.pose.orientation.w = 1.0
                pub.publish(msg)
            time.sleep(.15)
        r = RobotState(name="robot1", path=[Location(x=-13.5, y=-7.7, level_name="L1")])
        r.mode.mode = r.mode.MODE_WAITING
        fleet.publish(FleetState(name="repair", robots=[r]))
        lanes.publish(LaneStates(fleet_name="repair", closed_lanes=[0]))
        data = json.dumps({"booking": {"id": "smoke"}, "status": "completed"})
        task.publish(String(data=data))
        task.publish(String(data=data))

        def received():
            state = snapshot()
            first, second = state["robots"]
            return (first["availability"] == second["availability"] == "FRESH"
                    and first["state"] == "WAITING" and len(first["trail"][0]) == 2
                    and second["pose"]["source"] == "/cell_b/robot2/amcl_pose"
                    and first["plan"]["points"][0][0] == -13.5
                    and state["lanes"][0]["closed"] == [0]
                    and state["task"][0]["status"] == "completed"
                    and len([event for event in state["events"] if event["type"] == "task"]) == 1
                    and state["traffic"] == [])
        time.sleep(.25)
        wait_for(received)
        def stale():
            first = snapshot()["robots"][0]
            return first["availability"] == "STALE" and first["plan"] is None
        wait_for(stale)
        print("ROS 155 synthetic telemetry verified: two poses, path, waiting, lane, task, stale")
    finally:
        if process is not None:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
            assert process.wait(timeout=8) == 0
            process.stdout.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
