"""Observe normalized events and optional ROS telemetry without publishing commands."""
import argparse
import json
import time
from pathlib import Path

from benchmark import normalize


class ClockEpoch:
    def __init__(self):
        self.previous = None
        self.epoch = 0

    def update(self, value):
        if self.previous is not None and value < self.previous:
            self.epoch += 1
        self.previous = value
        return self.epoch


def stamp(value):
    return value.sec + value.nanosec / 1e9


def subscribe_telemetry(node, observe, robots, with_clock, odom_topic):
    from action_msgs.msg import GoalStatusArray
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from nav_msgs.msg import Odometry
    from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
    from repair_interfaces.msg import SystemStatus
    from rosgraph_msgs.msg import Clock
    from std_msgs.msg import String
    from tf2_msgs.msg import TFMessage

    latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    epoch = ClockEpoch()
    previous_robots = {}
    previous_bookings = {}

    def clock_sample(msg):
        value = stamp(msg.clock)
        observe("clock_sample", timestamp=value, clock_type="ros_sim", clock_epoch=epoch.update(value))

    def position(kind, robot, msg, **fields):
        pose = msg.pose.pose.position
        observe(kind, robot_id=robot, frame_id=msg.header.frame_id,
                source_stamp_s=stamp(msg.header.stamp), x=pose.x, y=pose.y, **fields)

    def transforms(robot, msg, static):
        for tf in msg.transforms:
            observe("tf_sample", robot_id=robot, frame_id=tf.header.frame_id,
                    child_frame_id=tf.child_frame_id, source_stamp_s=stamp(tf.header.stamp),
                    static=static, x=tf.transform.translation.x, y=tf.transform.translation.y)

    def actions(robot, msg):
        for status in msg.status_list:
            observe("action_observation", robot_id=robot, action_status=status.status,
                    goal_uuid=bytes(status.goal_info.goal_id.uuid).hex(),
                    goal_source_stamp_s=stamp(status.goal_info.stamp))

    def system(msg):
        for robot in msg.robots:
            if robot.robot_id not in robots:
                continue
            observation = (robot.state, robot.task_id, robot.location)
            if previous_robots.get(robot.robot_id) != observation:
                previous_robots[robot.robot_id] = observation
                observe("control_observation", robot_id=robot.robot_id, control_task_id=robot.task_id,
                        robot_state=robot.state, offline=robot.state == robot.OFFLINE,
                        location=robot.location)

    def relay(msg):
        try:
            payload = json.loads(msg.data)
            booking = payload["booking"]["id"]
            assigned = payload.get("assigned_to") or {}
            state = (payload.get("status"), payload.get("active_phase"), assigned.get("name"))
            if previous_bookings.get(booking) != state:
                previous_bookings[booking] = state
                observe("rmf_task_state", backend_task_id=booking, backend_status=state[0],
                        activity_id=state[1], robot_id=state[2])
        except (ValueError, TypeError, KeyError, AttributeError):
            node.get_logger().warning("Unrecognized RMF task-state observation")

    if robots:
        node.create_subscription(SystemStatus, "/control/status", system, qos_profile_sensor_data)
        node.create_subscription(String, "/repair_rmf/task_states", relay, latched)
    if with_clock:
        node.create_subscription(Clock, "/clock", clock_sample, qos_profile_sensor_data)
    for robot in robots:
        root = f"/{robot}"
        node.create_subscription(PoseWithCovarianceStamped, f"{root}/amcl_pose",
                                 lambda msg, r=robot: position("pose_sample", r, msg), qos_profile_sensor_data)
        node.create_subscription(Odometry, f"{root}/{odom_topic}",
                                 lambda msg, r=robot: position("odom_sample", r, msg,
                                                               vx=msg.twist.twist.linear.x,
                                                               wz=msg.twist.twist.angular.z),
                                 qos_profile_sensor_data)
        node.create_subscription(TFMessage, f"{root}/tf",
                                 lambda msg, r=robot: transforms(r, msg, False), qos_profile_sensor_data)
        node.create_subscription(TFMessage, f"{root}/tf_static",
                                 lambda msg, r=robot: transforms(r, msg, True), latched)
        node.create_subscription(GoalStatusArray, f"{root}/move_to/_action/status",
                                 lambda msg, r=robot: actions(r, msg), latched)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--topic", default="/benchmark/events")
    parser.add_argument("--robot", action="append", default=[], help="subscribe to namespaced ROS telemetry")
    parser.add_argument("--clock", action="store_true", help="collect /clock and assign reset epochs")
    parser.add_argument("--odom-topic", default="odom", help="robot-relative odometry topic")
    parser.add_argument("--seconds", type=float, default=120)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("seconds must be positive")
    metadata = json.loads(args.metadata.read_text())
    if any(metadata.get(key) in ("", None) for key in
           ("run_id", "scenario_id", "source_sha", "config_id", "backend", "robot_count")):
        parser.error("fill in the metadata template before collection")
    metadata.update(schema_version=1, environment="isaac", evidence_type="isaac")
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node("benchmark_passive_collector")
    try:
        with args.out.open("x", buffering=1) as stream:
            def save(fields):
                try:
                    row = {**fields, **metadata}
                    row["received_wall_unix_s"] = time.time()
                    normalize([row])
                except (ValueError, TypeError, KeyError) as error:
                    node.get_logger().error(f"invalid benchmark event: {error}")
                    return
                print(json.dumps(row, ensure_ascii=False), file=stream)

            def receive(message):
                try:
                    save(json.loads(message.data))
                except (ValueError, TypeError) as error:
                    node.get_logger().error(f"invalid benchmark JSON: {error}")

            def observe(kind, **fields):
                save({"event_type": kind, "timestamp": time.monotonic(), "clock_type": "monotonic",
                      "clock_epoch": 0, **fields})

            node.create_subscription(String, args.topic, receive, qos_profile_sensor_data)
            if args.robot or args.clock:
                subscribe_telemetry(node, observe, args.robot, args.clock, args.odom_topic)
            deadline = time.monotonic() + args.seconds
            while rclpy.ok() and time.monotonic() < deadline:
                rclpy.spin_once(node, timeout_sec=min(0.2, max(0.0, deadline - time.monotonic())))
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
