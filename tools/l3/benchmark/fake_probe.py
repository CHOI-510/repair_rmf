"""Fake ROS probe using the common control_backend_e2e readiness criteria."""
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

from scenarios import BATCHES, HOMES, POINTS


def main():
    backend, output, run_id, source_sha, config_id, scenario, stage = sys.argv[1:]
    batches = BATCHES[scenario]
    robot_ids = sorted({robot for batch in batches for robot, _ in batch})
    if os.environ.get("ROS_DOMAIN_ID") != "154":
        raise RuntimeError("use run_fake.py to configure the isolated benchmark domain")
    out = Path(output).resolve()
    processes = []
    seen = {robot: dict(pose=None, stamp=None, robot=None, goals={}) for robot in robot_ids}
    tasks = {}
    active = {}
    rclpy.init()
    node = rclpy.create_node("benchmark_fake")
    log = (out / "events.jsonl").open("x", buffering=1)

    def emit(kind, timestamp=None, **fields):
        event = dict(schema_version=1, run_id=run_id, scenario_id=scenario, backend=backend, measurement_stage=stage,
                     environment="fake", evidence_type="fake_e2e", source_sha=source_sha,
                     config_id=config_id, robot_count=len(robot_ids),
                     event_type=kind, timestamp=time.monotonic() if timestamp is None else timestamp, clock_type="monotonic", **fields)
        print(json.dumps(event), file=log)

    def launch(name, *command):
        if command[:2] == ("ros2", "run"):
            executable = get_executable_path(package_name=command[2], executable_name=command[3])
            if not executable:
                raise RuntimeError(f"missing executable {command[2:4]}")
            command = (executable, *command[4:])
        with (out / name).open("w") as stream:
            process = subprocess.Popen(command, stdout=stream, stderr=subprocess.STDOUT)
        processes.append(process)
        return process

    def wait(predicate, label, timeout=35):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.05)
            if predicate():
                return
            if any(proc.poll() is not None for proc in processes):
                raise RuntimeError(f"stack process exited during {label}")
        raise TimeoutError(label)

    def pose(robot, msg):
        point = msg.pose.pose.position
        data = seen[robot]
        data["pose"] = (point.x, point.y)
        data["stamp"] = time.monotonic()
        attempt = active.get(robot)
        if attempt is not None:
            emit("pose_sample", timestamp=data["stamp"], robot_id=robot, task_id=attempt["id"],
                 frame_id=msg.header.frame_id, x=point.x, y=point.y)

    def action(robot, msg):
        data = seen[robot]
        attempt = active.get(robot)
        for status in msg.status_list:
            goal = bytes(status.goal_info.goal_id.uuid).hex()
            previous = data["goals"].get(goal)
            data["goals"][goal] = status.status
            if attempt is None or goal in attempt["old_goals"] or previous == status.status:
                continue
            kind = {2: "action_start", 4: "action_terminal", 5: "action_terminal",
                    6: "action_terminal"}.get(status.status)
            if kind:
                attempt["action_times"][kind] = time.monotonic()
                emit(kind, robot_id=robot, task_id=attempt["id"], goal_uuid=goal,
                     action_status=status.status)

    def task(msg):
        payload = json.loads(msg.data)
        booking = payload["booking"]["id"]
        status = payload.get("status")
        if tasks.get(booking) != status:
            assigned = payload.get("assigned_to") or {}
            emit("rmf_task_state", backend_task_id=booking, robot_id=assigned.get("name"),
                 activity_id=payload.get("active_phase"), backend_status=status)
        tasks[booking] = status

    def at(robot, location):
        data = seen[robot]
        current = data["robot"]
        return (data["pose"] and time.monotonic() - data["stamp"] < 1
                and math.dist(data["pose"], POINTS[location]) < 0.2
                and current and current.location == location
                and current.state in (current.CHARGING, current.WAITING) and not current.task_id)

    def control(msg):
        for robot in msg.robots:
            if robot.robot_id in seen:
                seen[robot.robot_id]["robot"] = robot

    qos = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    for robot in robot_ids:
        node.create_subscription(PoseWithCovarianceStamped, f"/{robot}/amcl_pose",
                                 lambda msg, name=robot: pose(name, msg), 10)
        node.create_subscription(GoalStatusArray, f"/{robot}/move_to/_action/status",
                                 lambda msg, name=robot: action(name, msg), qos)
    node.create_subscription(String, "/repair_rmf/task_states", task, qos)
    node.create_subscription(SystemStatus, "/control/status", control, 10)
    client = node.create_client(Summon, "/robot/summon")
    robots_arg = f"robots:={','.join(robot_ids)}"
    robot_command = ("ros2", "launch", "repair_bringup", "pc_a.launch.py",
                     "use_fake:=true", robots_arg)
    try:
        emit("run_start")
        robot_stack = launch("pc_a.log", *robot_command)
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
               "-p", f"move_backend:={backend}", "-p", robots_arg,
               "-p", "rmf_waypoints:=charge_B:test_goal", "-p", f"db_path:={out}/control.db")
        wait(lambda: all(at(robot, HOMES[robot]) for robot in robot_ids)
             and client.service_is_ready(), "baseline readiness")
        settle_until = time.monotonic() + 3
        wait(lambda: time.monotonic() >= settle_until and
             (backend == "fsm" or (node.count_subscribers("/task_api_requests") > 0
                                   and node.count_publishers("/repair_rmf/task_states") > 0)),
             "discovery settle")
        if scenario == "S08":
            fault = {"fault_id": "fake-stack-offline", "robot_id": "robot1"}
            emit("fault", **fault, cause="fixture_stack_shutdown")
            robot_stack.send_signal(signal.SIGINT)
            robot_stack.wait(timeout=12)
            processes.remove(robot_stack)
            wait(lambda: seen["robot1"]["robot"].state == seen["robot1"]["robot"].OFFLINE
                 and time.monotonic() - seen["robot1"]["stamp"] >= 1.5, "offline and pose gap")
            emit("fault_detected", **fault)
            if backend == "rmf":
                wait(lambda: "DIRECT_TASKS disabled" in (out / "rmf.log").read_text(),
                     "RMF decommission")
            launch("pc_a-restart.log", *robot_command)
            wait(lambda: at("robot1", "charge_A") and
                 (backend == "fsm" or (out / "rmf.log").read_text().count("DIRECT_TASKS enabled") >= 2),
                 "online with fresh pose and backend ready")
            emit("recovered", **fault)

        sequence = 0
        for index, batch in enumerate(batches):
            if index:
                next_request = time.monotonic() + 1
                wait(lambda: time.monotonic() >= next_request, "inter-request interval")
            old_tasks = set(tasks)
            resolved = []
            for robot, location in batch:
                sequence += 1
                emit("request", robot_id=robot, task_id=f"summon-{sequence}", target=location,
                     after_fault=scenario == "S08")
                active[robot] = dict(id=f"summon-{sequence}", target=location,
                                     old_goals=set(seen[robot]["goals"]), action_times={},
                                     future=client.call_async(Summon.Request(robot_id=robot, location=location)))

            def batch_done():
                for robot, attempt in list(active.items()):
                    future = attempt["future"]
                    if not future.done():
                        continue
                    result = future.result()
                    if not result or not result.accepted:
                        raise RuntimeError(f"summon rejected: {result.message if result else 'no response'}")
                    ids = {"robot_id": robot, "task_id": attempt["id"]}
                    if not attempt.get("accepted"):
                        emit("request_accepted", **ids)
                        attempt["accepted"] = True
                    state = seen[robot]["robot"]
                    if state and state.state == state.FAILED:
                        raise RuntimeError(f"{robot} reported FAILED before successful arrival")
                    goals = {key: status for key, status in seen[robot]["goals"].items()
                             if key not in attempt["old_goals"]}
                    new_tasks = {key: value for key, value in tasks.items() if key not in old_tasks}
                    if (at(robot, attempt["target"]) and list(goals.values()) == [4]
                            and (backend == "fsm" or list(new_tasks.values()) == ["completed"])):
                        emit("terminal", status="success", **ids, goal_uuid=next(iter(goals)),
                             backend_task_id=next(iter(new_tasks), None))
                        resolved.append(attempt["action_times"])
                        del active[robot]
                return not active

            wait(batch_done, "goal result, destination and backend terminal")
            if len(batch) > 1:
                starts = [times.get("action_start") for times in resolved]
                ends = [times.get("action_terminal") for times in resolved]
                overlapping = None not in starts + ends and max(starts) < min(ends)
                emit("verification", check="parallel_action_overlap",
                     status="pass" if overlapping else "fail")
                if not overlapping:
                    raise RuntimeError("parallel Action execution not observed")
    except (Exception, KeyboardInterrupt) as error:
        for robot, attempt in active.items():
            emit("terminal", robot_id=robot, task_id=attempt["id"],
                 status="timeout" if isinstance(error, (TimeoutError, KeyboardInterrupt)) else "failure",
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
