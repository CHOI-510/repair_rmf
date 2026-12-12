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
    from rmf_traffic_msgs.msg import NegotiationConclusion, NegotiationNotice, Participants
    from events import task_update
    from input_formats import evidence_event

    last_control_stamp = 0
    last_clock = None
    location_topics = dict(args.pose_topic)

    sequence = count()
    latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)

    def emit(kind, key, **fields):
        monitor.apply(dict(fields, type=kind, key=key, at=time.monotonic(),
                           id=f"ros:{next(sequence)}"))

    def heartbeat(key):
        emit("health", key, status="RECEIVED")

    def pose(robot, x, y, yaw, source, stamp):
        if all(map(math.isfinite, (x, y, yaw))):
            emit("pose", robot, x=x, y=y, yaw=yaw, level=args.level, source=source, source_stamp=stamp)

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
             location_topics.get(robot, f"/{robot}/amcl_pose"), stamp / 1e9)

    if args.mode == "live-isaac":
        from repair_rmf.tf_pose import attach as attach_tf

        from rosgraph_msgs.msg import Clock

        def clock(msg):
            nonlocal last_clock, last_control_stamp
            stamp = msg.clock.sec * 10**9 + msg.clock.nanosec
            if last_clock is not None and stamp < last_clock:
                stamps.clear()
                last_control_stamp = 0
                for robot in args.robots:
                    emit("pose_health", robot, status="CLOCK_RESET", source="/clock")
            last_clock = stamp

        node.create_subscription(Clock, "/clock", clock, qos_profile_sensor_data)
        reasons = {}

        def tick(robot, state):
            current = state.get()
            if current is None:
                reason = state.stale_reason()
                if reasons.get(robot) != reason:
                    emit("pose_health", robot, status=reason.upper(), source="/clock · TF")
                reasons[robot] = reason
            elif stamps.get(robot) != state.stamp:
                stamps[robot] = state.stamp
                if reasons.pop(robot, None):
                    emit("notice", robot, status="POSE_RECOVERED", source="/clock · TF")
                pose(robot, *current, f"/{robot}/tf · /clock", state.stamp)
        for robot in args.robots:
            state = attach_tf(node, robot)
            node.create_timer(0.2, lambda robot=robot, state=state: tick(robot, state))
    elif not args.rmf_pose:
        for robot in args.robots:
            node.create_subscription(PoseWithCovarianceStamped,
                                     location_topics.get(robot, f"/{robot}/amcl_pose"),
                                     lambda msg, robot=robot: amcl(robot, msg), qos_profile_sensor_data)

    modes = {0: "IDLE", 1: "CHARGING", 2: "MOVING", 3: "PAUSED", 4: "WAITING",
             5: "EMERGENCY", 6: "GOING_HOME", 7: "DOCKING", 8: "ADAPTER_ERROR",
             9: "CLEANING"}

    def fleet(msg):
        if msg.name != args.fleet:
            return
        heartbeat("/fleet_states")
        for robot in msg.robots:
            if robot.name not in args.robots:
                continue
            emit("registration", robot.name, fleet=msg.name, status="REPORTED",
                 source="/fleet_states")
            if args.rmf_pose:
                p = robot.location
                stamp = p.t.sec * 10**9 + p.t.nanosec
                if (p.level_name == args.level and stamp > stamps.get(robot.name, 0)
                        and abs(node.get_clock().now().nanoseconds - stamp) <= 3 * 10**9):
                    stamps[robot.name] = stamp
                    pose(robot.name, p.x, p.y, p.yaw, "/fleet_states · Fake model", stamp / 1e9)
            emit("robot", robot.name, status=modes.get(robot.mode.mode, "UNKNOWN"),
                 source="/fleet_states")
            points = [[p.x, p.y, p.level_name] for p in robot.path
                      if math.isfinite(p.x) and math.isfinite(p.y)]
            emit("plan", robot.name, points=points, source="/fleet_states RobotState.path")

    def lanes(msg):
        if msg.fleet_name == args.fleet:
            emit("health", "/lane_states", status="SNAPSHOT")
            emit("lanes", msg.fleet_name, closed=list(msg.closed_lanes),
                 source="/lane_states", status="Reported snapshot")

    def task(msg):
        try:
            state = json.loads(msg.data)
            event = task_update(state)
            if event["key"]:
                dedup = json.dumps(state, sort_keys=True)
                heartbeat(args.task_topic)
                key = event.pop("key")
                event.pop("type")
                if last_tasks.get(key) != dedup:
                    last_tasks[key] = dedup
                    emit("task", key, **event, source=args.task_topic)
        except (ValueError, AttributeError, TypeError):
            node.get_logger().warning("Ignoring malformed task state")

    def control(msg):
        nonlocal last_control_stamp
        stamp = msg.stamp.sec * 10**9 + msg.stamp.nanosec
        reference = last_clock if args.mode == "live-isaac" else node.get_clock().now().nanoseconds
        if reference is None or stamp <= last_control_stamp or abs(reference - stamp) > 3 * 10**9:
            return
        last_control_stamp = stamp
        heartbeat("/control/status")
        emit("control", "control", **control_snapshot(msg, args.robots))

    def evidence(msg):
        try:
            event = evidence_event(json.loads(msg.data), time.monotonic())
            event["source"] = event.get("source") or args.events_topic
            monitor.apply(event)
            heartbeat(args.events_topic)
        except (ValueError, AttributeError, TypeError, KeyError):
            node.get_logger().warning("Ignoring incompatible visualization event")

    def participants(msg):
        source = "/rmf_traffic/participants"
        current = {p.description.name: p.id for p in msg.participants
                   if p.description.owner == args.fleet}
        emit("health", source, status="SNAPSHOT")
        for robot in args.robots:
            emit("participant", robot, participant=current.get(robot), source=source,
                 status="REGISTERED" if robot in current else "NOT_REPORTED")

    def negotiation(msg):
        source = "/rmf_traffic/negotiation_notice"
        if isinstance(msg, NegotiationNotice):
            detail = "participants " + ", ".join(map(str, msg.participants))
            status = "NEGOTIATION"
        else:
            source = "/rmf_traffic/negotiation_conclusion"
            detail = "selected participants " + ", ".join(str(row.participant) for row in msg.table)
            status = "RESOLVED" if msg.resolved else "ABANDONED"
        emit("traffic", f"schedule:{msg.conflict_version}", status=status, detail=detail,
             source=source)

    last_tasks = {}
    node.create_subscription(Participants, "/rmf_traffic/participants", participants, latched)
    node.create_subscription(NegotiationNotice, "/rmf_traffic/negotiation_notice", negotiation, 10)
    node.create_subscription(NegotiationConclusion, "/rmf_traffic/negotiation_conclusion",
                             negotiation, 10)
    node.create_subscription(FleetState, "/fleet_states", fleet, qos_profile_sensor_data)
    node.create_subscription(LaneStates, "/lane_states", lanes, latched)
    node.create_subscription(String, args.task_topic, task, latched)
    if args.control_status:
        from repair_interfaces.msg import SystemStatus
        from control_input import snapshot as control_snapshot

        node.create_subscription(SystemStatus, "/control/status", control, qos_profile_sensor_data)
    if args.events_topic:
        node.create_subscription(String, args.events_topic, evidence, qos_profile_sensor_data)
