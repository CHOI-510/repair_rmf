"""Shared RMF fleet with independent Level 1 motion state per ROS node."""
import math
import queue
import signal
import sys
import time
from datetime import timedelta
from pathlib import Path

import rclpy
import rmf_adapter
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.action import ActionClient
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from repair_interfaces.action import MoveTo
from std_srvs.srv import SetBool
from rmf_traffic_msgs.msg import ItineraryClear, ItineraryDelay, ItinerarySet
from rclpy.qos import QoSProfile, ReliabilityPolicy
from schedule_gate import SchedulePlans, point_segment_distance, trajectory_segment
from repair_rmf.adapter import EFC, FakeFleet
from repair_rmf.adapter import LEVEL


class Robot(FakeFleet):
    # Bootstrap one existing motion state machine without its single-fleet constructor.
    # The upstream tick enrolls a hard-coded robot1, so enrollment is owned here.
    def __init__(self, name, config, fleet, timed):
        Node.__init__(self, f'l2_{name}')
        self.name = name
        self.timed = timed
        self.pending = None
        self.replacement = None
        self.replacement_pose = None
        self.peer = None
        self.blocked_at = None
        self.itineraries = SchedulePlans()
        if timed:
            self.plans = self.create_publisher(ItinerarySet, f'/{name}/l2_itinerary', 10)
            qos = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE)
            for message_type, suffix in ((ItinerarySet, 'set'), (ItineraryDelay, 'delay'),
                                         (ItineraryClear, 'clear')):
                self.create_subscription(message_type, f'/rmf_traffic/itinerary_{suffix}',
                                         self.on_itinerary, qos)
        self.fleet = fleet
        self.robot_config = config.get_known_robot_configuration(name)
        if self.robot_config is None:
            raise ValueError(f'missing fleet configuration for {name}')
        self.inbox = queue.SimpleQueue()
        self.motion = self.update_handle = self.pose = self.tf = None
        self.pose_received = -math.inf
        self.last_stamp_ns = -1
        self.available = self.shutting_down = self.observe_only = False
        self.observe_applied = self.reported_offline = False
        self.soc, self.pose_timeout, self.goal_timeout = 1.0, 1.0, 30.0
        self.action = ActionClient(self, MoveTo, f'/{name}/move_to')
        self.create_subscription(
            PoseWithCovarianceStamped, f'/{name}/amcl_pose', self.on_pose, 10
        )
        self.create_timer(0.1, self.tick)

    def on_itinerary(self, message):
        plan = self.itineraries.apply(message)
        if plan is None or self.update_handle is None:
            return
        handle = self.update_handle.more()
        if handle is not None and handle.unstable_get_participant().id == message.participant:
            self.plans.publish(plan)

    def navigate(self, destination, execution):
        self.get_logger().info(f"RMF_WAYPOINT index={destination.graph_index} xy={destination.xy}")
        if not execution.okay():
            return
        motion = self.motion
        task_id = self.update_handle.more().current_task_id()
        if self.replacement is not None and self.replacement[2] == task_id:
            self.replacement = (destination, execution, task_id, self.replacement[3])
            return
        if (motion is not None and motion.task_id == task_id
                and not motion.execution.identifier.is_same(execution.identifier)):
            # RMF may deliver the approved plan before the old Action result.
            self.replacement = (destination, execution, task_id, time.monotonic())
            self.replacement_pose = None
            self.stop_motion(motion, 'rmf_replacement')
            return
        self.dispatch_navigation(destination, execution)

    def dispatch_navigation(self, destination, execution):
        if self.timed and execution.okay() and math.dist(self.pose[:2], destination.xy) > 0.13:
            self.pending = (destination, execution, self.pose[:2], time.monotonic(), False)
            self.blocked_at = None
        else:
            super().navigate(destination, execution)

    def dispatch_replacement(self):
        if self.replacement is None:
            return
        destination, execution, task_id, queued = self.replacement
        if not execution.okay() or self.update_handle.more().current_task_id() != task_id:
            self.replacement = None
            return
        if time.monotonic() - queued > self.goal_timeout:
            self.replacement = None
            self.cancel_task(task_id, 'replacement_stop_unconfirmed')
            return
        if self.motion is not None or not self.available:
            self.replacement_pose = None
            return
        current = (self.last_stamp_ns, self.pose[:2])
        previous = self.replacement_pose
        if previous is None or math.dist(previous[1], current[1]) > 0.025:
            self.replacement_pose = current
            return
        if current[0] - previous[0] < 200_000_000:
            return
        self.replacement = None
        self.get_logger().info(f'REPLAN_RESUME task={task_id} after_terminal_and_stationary_pose')
        self.dispatch_navigation(destination, execution)

    def dispatch_pending(self):
        if self.pending is None:
            return
        destination, execution, start, since, reported = self.pending
        if not execution.okay():
            self.pending = None
            return
        handle = self.update_handle.more()
        participant = handle.unstable_get_participant()
        plan = self.itineraries.plans.get(participant.id)
        departure = None
        if plan is not None and plan.plan == participant.current_plan_id:
            segment = trajectory_segment(plan, LEVEL, start, destination.xy)
            departure = segment[0].time if segment else None
        if departure is None or not self.available:
            if time.monotonic() - since > self.goal_timeout:
                self.pending = None
                self.cancel_task(handle.current_task_id(), 'schedule_gate_unavailable')
            return
        now = self.get_clock().now().nanoseconds
        if now < departure:
            if not reported:
                self.get_logger().info(
                    f'RMF_PLANNED_WAIT participant={participant.id} plan={plan.plan} until_ns={departure}'
                )
                self.pending = (destination, execution, start, since, True)
            return
        if self.peer is not None and not self.peer_clear(start, destination.xy):
            if self.blocked_at is None:
                self.blocked_at = time.monotonic()
                self.get_logger().warning('BOTTLENECK_HOLD peer active, stale, or occupies route')
            elif time.monotonic() - self.blocked_at >= 6.0:
                self.pending = None
                self.get_logger().warning('BOTTLENECK_REJECT peer route clearance unavailable')
                self.cancel_task(handle.current_task_id(), 'bottleneck_clearance_unavailable')
            return
        self.pending = None
        if reported:
            self.get_logger().info(f'RMF_PLANNED_RESUME participant={participant.id} plan={plan.plan}')
        self.plans.publish(plan)
        super().navigate(destination, execution)

    def peer_clear(self, start, target):
        peer = self.peer
        return (peer.pose is not None and time.monotonic() - peer.pose_received <= peer.pose_timeout
                and peer.motion is None
                and point_segment_distance(peer.pose[:2], start, target) >= 1.34)

    def tick(self):
        if self.update_handle is None:
            import numpy as np

            if (self.shutting_down or time.monotonic() - self.pose_received > self.pose_timeout
                    or not self.action.server_is_ready()):
                return
            self.callbacks = EFC.RobotCallbacks(
                lambda destination, execution: self.inbox.put(('navigate', destination, execution)),
                lambda activity: self.inbox.put(('stop', activity, None)),
                lambda category, _, execution: self.inbox.put(('unsupported', category, execution)),
            )
            self.update_handle = self.fleet.add_robot(
                self.name, EFC.RobotState(LEVEL, np.array(self.pose), self.soc),
                self.robot_config, self.callbacks,
            )
            if self.update_handle is None:
                raise RuntimeError(f'enrollment rejected for {self.name}')
            self.get_logger().info(f'REGISTERED {self.name}')
        super().tick()
        self.dispatch_replacement()
        self.dispatch_pending()


def main():
    server_uri = sys.argv[1]
    paths = Path(__file__).parent / 'config'
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    config = EFC.FleetConfiguration.from_config_files(
        str(paths / 'fleet.yaml'), str(paths / ('junction.yaml' if '--junction' in sys.argv[2:] else 'graph.yaml')), server_uri
    )
    if config is None:
        raise RuntimeError('invalid fleet configuration')
    adapter = rmf_adapter.Adapter.make('l2_fleet_adapter', wait_time=timedelta(seconds=15))
    if adapter is None:
        raise RuntimeError('RMF schedule unavailable')
    executor = SingleThreadedExecutor()
    robots = []
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    adapter.start()
    try:
        fleet = adapter.add_easy_fleet(config)
        if fleet is None:
            raise RuntimeError('RMF rejected fleet')
        for name in ('robot1', 'robot2'):
            robot = Robot(name, config, fleet, "--timed" in sys.argv[2:])
            robots.append(robot)
            executor.add_node(robot)
        def set_closed(request, response):
            update = fleet.more()
            operation = update.close_lanes if request.data else update.open_lanes
            operation([4, 5, 6, 7])
            response.success = True
            return response

        robots[0].create_service(SetBool, '/l2/test_central_closure', set_closed)
        if '--guard' in sys.argv[2:]:
            robots[0].peer, robots[1].peer = robots[1], robots[0]
        if '--negotiate' in sys.argv[2:]:
            from conflict_fixture import inject_against_active, inject_conflict

            def conflict(request, response):
                if request.data:
                    if robots[0].motion is None and robots[1].motion is not None:
                        response.success = inject_against_active(*robots)
                    else:
                        response.message = 'requires idle robot1 and active robot2'
                    return response
                if any(robot.motion or not robot.available for robot in robots):
                    response.message = 'fixture requires two commissioned idle robots'
                    return response
                inject_conflict(adapter, robots)
                response.success = True
                return response

            robots[0].create_service(SetBool, '/l2/inject_schedule_conflict', conflict)

            def clear_virtual_route(_request, response):
                if robots[0].motion is not None:
                    response.message = 'fixture participant must remain idle'
                    return response
                robots[0].update_handle.more().unstable_get_participant().clear()
                response.success = True
                return response

            robots[0].create_service(SetBool, '/l2/clear_virtual_route', clear_virtual_route)
        if '--replace' in sys.argv[2:]:
            from conflict_fixture import replace_with_hold

            def replace(_request, response):
                if robots[0].motion is None:
                    response.message = 'fixture requires active robot1 MoveTo'
                    return response
                replace_with_hold(adapter, robots[0])
                response.success = True
                return response

            robots[0].create_service(SetBool, '/l2/replace_active_plan', replace)
        while not stopping and rclpy.ok():
            executor.spin_once(timeout_sec=0.2)
    finally:
        adapter.stop()
        for robot in robots:
            robot.destroy_node()
        executor.shutdown()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
