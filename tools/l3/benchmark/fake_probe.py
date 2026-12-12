"""S01 Fake ROS probe using the common control_backend_e2e readiness criteria."""
import json
import math
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import rclpy
from ament_index_python.packages import get_package_share_directory
from action_msgs.msg import GoalStatusArray
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.qos import DurabilityPolicy, QoSProfile
from ros2run.api import get_executable_path
from repair_interfaces.msg import SystemStatus
from repair_interfaces.srv import Summon
from std_msgs.msg import String


def main():
    backend, output, run_id, source_sha, config_id = sys.argv[1:]
    if os.environ.get("ROS_DOMAIN_ID") != "154":
        raise RuntimeError("use run_fake.py to configure the isolated benchmark domain")
    out = Path(output).resolve()
    processes = []
    seen = dict(pose=None, robot=None, goals={}, tasks={})
    rclpy.init()
    node = rclpy.create_node("benchmark_s01")
    log = (out / "events.jsonl").open("x", buffering=1)

    def emit(kind, **fields):
        event = dict(schema_version=1, run_id=run_id, scenario_id="S01", backend=backend,
                     environment="fake", evidence_type="fake_e2e", source_sha=source_sha,
                     config_id=config_id, robot_count=1, robot_id="robot1", task_id="summon-1",
                     event_type=kind, timestamp=time.monotonic(), clock_type="monotonic", **fields)
        print(json.dumps(event), file=log)

    def launch(name, *command):
        if command[:2] == ("ros2", "run"):
            executable = get_executable_path(package_name=command[2], executable_name=command[3])
            if not executable:
                raise RuntimeError(f"missing executable {command[2:4]}")
            command = (executable, *command[4:])
        with (out / name).open("w") as stream:
            processes.append(subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT))

    def wait(predicate, label, timeout=35):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.05)
            if predicate():
                return
            if any(proc.poll() is not None for proc in processes):
                raise RuntimeError(f"stack process exited during {label}")
        raise TimeoutError(label)

    def pose(msg):
        point = msg.pose.pose.position
        seen["pose"] = (point.x, point.y)

    def action(msg):
        seen["goals"].update({bytes(s.goal_info.goal_id.uuid).hex(): s.status for s in msg.status_list})

    def task(msg):
        payload = json.loads(msg.data)
        seen["tasks"][payload["booking"]["id"]] = payload.get("status")

    def at(location, point):
        robot = seen["robot"]
        return (seen["pose"] and math.dist(seen["pose"], point) < 0.2
                and robot and robot.location == location and robot.state != robot.MOVING)

    qos = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(PoseWithCovarianceStamped, "/robot1/amcl_pose", pose, 10)
    node.create_subscription(GoalStatusArray, "/robot1/move_to/_action/status", action, qos)
    node.create_subscription(String, "/repair_rmf/task_states", task, qos)
    node.create_subscription(SystemStatus, "/control/status", lambda msg: seen.update(
        robot=next((r for r in msg.robots if r.robot_id == "robot1"), None)), 10)
    client = node.create_client(Summon, "/robot/summon")
    requested = False
    try:
        emit("run_start")
        launch("pc_a.log", "ros2", "launch", "repair_bringup", "pc_a.launch.py",
               "use_fake:=true", "robots:=robot1")
        if backend == "rmf":
            # Upstream launch fixes domain 141 and relay port 7878. Start the same
            # executables with the same Fake config and an experiment-local relay.
            config = Path(get_package_share_directory("repair_rmf")) / "config"
            with socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                port = listener.getsockname()[1]
            launch("schedule.log", "ros2", "run", "rmf_traffic_ros2", "rmf_traffic_schedule")
            launch("relay.log", "ros2", "run", "repair_rmf", "task_state_relay",
                   "--ros-args", "-p", f"port:={port}")
            launch("rmf.log", "ros2", "run", "repair_rmf", "adapter", "--ros-args",
                   "-p", f"graph_file:={config / 'fake.graph.yaml'}",
                   "-p", f"fleet_file:={config / 'fake.fleet.yaml'}",
                   "-p", f"server_uri:=ws://127.0.0.1:{port}/_internal",
                   "-p", "goal_timeout_sec:=12.0")
            wait(lambda: "DIRECT_TASKS enabled" in (out / "rmf.log").read_text(), "RMF enrollment")
        launch("control.log", "ros2", "run", "repair_control", "control_node", "--ros-args",
               "-p", f"move_backend:={backend}", "-p", "robots:=robot1",
               "-p", "rmf_waypoints:=charge_B:test_goal", "-p", f"db_path:={out}/control.db")
        wait(lambda: at("charge_A", (-15.5, -7.7)) and client.service_is_ready()
             and seen["robot"].state in (seen["robot"].CHARGING, seen["robot"].WAITING)
             and not seen["robot"].task_id, "baseline readiness")
        # The upstream test uses a shared discovery grace period after control readiness.
        settle_until = time.monotonic() + 3
        wait(lambda: time.monotonic() >= settle_until and
             (backend == "fsm" or (node.count_subscribers("/task_api_requests") > 0
                                   and node.count_publishers("/repair_rmf/task_states") > 0)),
             "discovery settle")
        old_goals, old_tasks = set(seen["goals"]), set(seen["tasks"])
        emit("request")
        requested = True
        future = client.call_async(Summon.Request(robot_id="robot1", location="charge_B"))
        wait(future.done, "summon response")
        result = future.result()
        if not result or not result.accepted:
            raise RuntimeError(f"summon rejected: {result.message if result else 'no response'}")
        emit("request_accepted")

        def done():
            if seen["robot"] and seen["robot"].state == seen["robot"].FAILED:
                raise RuntimeError("control reported FAILED before successful arrival")
            goals = {key: status for key, status in seen["goals"].items() if key not in old_goals}
            tasks = {key: status for key, status in seen["tasks"].items() if key not in old_tasks}
            return (at("charge_B", (-12.5, -7.7)) and list(goals.values()) == [4]
                    and (backend == "fsm" or list(tasks.values()) == ["completed"]))

        wait(done, "goal result, destination and backend terminal")
        goal = next(iter(set(seen["goals"]) - old_goals))
        backend_task = next(iter(set(seen["tasks"]) - old_tasks), None)
        emit("terminal", status="success", goal_uuid=goal, backend_task_id=backend_task)
    except (Exception, KeyboardInterrupt) as error:
        if requested:
            emit("terminal", status="timeout" if isinstance(error, (TimeoutError, KeyboardInterrupt)) else "failure",
                 failure_reason=str(error))
        raise
    finally:
        for proc in reversed(processes):
            if proc.poll() is None:
                proc.send_signal(signal.SIGINT)
        for proc in processes:
            try:
                proc.wait(timeout=14)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        log.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
