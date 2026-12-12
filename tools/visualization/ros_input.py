"""Subscribe to domain 155 telemetry. No ROS publishers or service clients."""
import json
import math
import time
from itertools import count


def attach(node, monitor, args):
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
    from rmf_fleet_msgs.msg import FleetState, LaneStates
    from std_msgs.msg import String

    sequence = count()
    latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)

    def emit(kind, key, **fields):
        monitor.apply(dict(fields, type=kind, key=key, at=time.monotonic(),
                           id=f"ros:{next(sequence)}"))

    def pose(robot, x, y, yaw, source):
        if all(map(math.isfinite, (x, y, yaw))):
            emit("pose", robot, x=x, y=y, yaw=yaw, level=args.level, source=source)

    stamps = {}

    def amcl(robot, message):
        stamp = message.header.stamp.sec * 10**9 + message.header.stamp.nanosec
        if message.header.frame_id != "map" or stamp <= stamps.get(robot, 0):
            return
        if abs(node.get_clock().now().nanoseconds - stamp) > 3 * 10**9:
            return
        p, q = message.pose.pose.position, message.pose.pose.orientation
        stamps[robot] = stamp
        pose(robot, p.x, p.y, math.atan2(2*(q.w*q.z + q.x*q.y), 1-2*(q.y*q.y + q.z*q.z)),
             f"/{robot}/amcl_pose")

    if args.mode == "live-isaac":
        from repair_rmf.tf_pose import attach as attach_tf

        def tick(robot, state):
            current = state.get()
            if current is None:
                stamps.pop(robot, None)
            elif stamps.get(robot) != state.stamp:
                stamps[robot] = state.stamp
                pose(robot, *current, f"/{robot}/tf · /clock")
        for robot in args.robots:
            state = attach_tf(node, robot)
            node.create_timer(0.2, lambda robot=robot, state=state: tick(robot, state))
    else:
        for robot in args.robots:
            node.create_subscription(PoseWithCovarianceStamped, f"/{robot}/amcl_pose",
                                     lambda msg, robot=robot: amcl(robot, msg), qos_profile_sensor_data)

    modes = {0: "IDLE", 1: "CHARGING", 2: "MOVING", 3: "PAUSED", 4: "WAITING",
             5: "EMERGENCY", 6: "GOING_HOME", 7: "DOCKING", 8: "ADAPTER_ERROR",
             9: "CLEANING"}

    def fleet(msg):
        if msg.name != args.fleet:
            return
        for robot in msg.robots:
            if robot.name not in args.robots:
                continue
            emit("robot", robot.name, status=modes.get(robot.mode.mode, "UNKNOWN"),
                 source="/fleet_states")
            points = [[p.x, p.y, p.level_name] for p in robot.path
                      if math.isfinite(p.x) and math.isfinite(p.y)]
            emit("plan", robot.name, points=points, source="/fleet_states RobotState.path")

    def lanes(msg):
        if msg.fleet_name == args.fleet:
            emit("lanes", msg.fleet_name, closed=list(msg.closed_lanes),
                 source="/lane_states", status="Reported snapshot")

    def task(msg):
        from events import task_update
        try:
            state = json.loads(msg.data)
            event = task_update(state)
            if event["key"]:
                dedup = json.dumps(state, sort_keys=True)
                key = event.pop("key")
                event.pop("type")
                if last_tasks.get(key) != dedup:
                    last_tasks[key] = dedup
                    emit("task", key, **event, source="/repair_rmf/task_states")
        except (ValueError, AttributeError, TypeError):
            node.get_logger().warning("Ignoring malformed task state")

    last_tasks = {}
    node.create_subscription(FleetState, "/fleet_states", fleet, qos_profile_sensor_data)
    node.create_subscription(LaneStates, "/lane_states", lanes, latched)
    node.create_subscription(String, "/repair_rmf/task_states", task, latched)
