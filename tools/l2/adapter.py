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
from rmf_traffic_msgs.msg import ItinerarySet
from rclpy.qos import qos_profile_sensor_data
from schedule_gate import trajectory_segment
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
        self.itineraries = {}
        if timed:
            self.plans = self.create_publisher(ItinerarySet, f"/{name}/l2_itinerary", 10)
            self.create_subscription(ItinerarySet, '/rmf_traffic/itinerary_set',
                                     self.on_itinerary, qos_profile_sensor_data)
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
        previous = self.itineraries.get(message.participant)
        if previous is None or message.itinerary_version > previous.itinerary_version:
            self.itineraries[message.participant] = message

    def navigate(self, destination, execution):
        self.get_logger().info(f"RMF_WAYPOINT index={destination.graph_index} xy={destination.xy}")
        if self.timed and execution.okay() and math.dist(self.pose[:2], destination.xy) > 0.13:
            self.pending = (destination, execution, self.pose[:2], time.monotonic(), False)
        else:
            super().navigate(destination, execution)

    def dispatch_pending(self):
        if self.pending is None:
            return
        destination, execution, start, since, reported = self.pending
        if not execution.okay():
            self.pending = None
            return
        handle = self.update_handle.more()
        participant = handle.unstable_get_participant()
        plan = self.itineraries.get(participant.id)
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
        self.pending = None
        if reported:
            self.get_logger().info(f'RMF_PLANNED_RESUME participant={participant.id} plan={plan.plan}')
        self.plans.publish(plan)
        super().navigate(destination, execution)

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
