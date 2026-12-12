"""Shared RMF fleet with independent Level 1 motion state per ROS node."""
import math
import queue
import signal
import sys
import time
from datetime import timedelta
from pathlib import Path

from action_msgs.msg import GoalStatus

import rclpy
import rmf_adapter
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.action import ActionClient
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from repair_interfaces.action import MoveTo
from std_srvs.srv import SetBool
from rmf_traffic_msgs.msg import (
    ItineraryClear, ItineraryDelay, ItinerarySet, NegotiationAck,
    NegotiationConclusion, NegotiationNotice,
)
from rclpy.qos import QoSProfile, ReliabilityPolicy
from schedule_gate import NegotiatedPlans, SchedulePlans, point_segment_distance, trajectory_segment
from repair_rmf.adapter import EFC, FakeFleet
from repair_rmf.adapter import LEVEL


class Robot(FakeFleet):
    # Bootstrap one existing motion state machine without its single-fleet constructor.
    # The upstream tick enrolls a hard-coded robot1, so enrollment is owned here.
    def __init__(self, name, config, fleet, timed, require_agreement=False,
                 handoff_on_plan_change=False):
        Node.__init__(self, f'l2_{name}')
        self.name = name
        self.timed = timed
        self.pending = None
        self.replacement = None
        self.replacement_pose = None
        self.settle_after = None
        self.pending_plan_id = None
        self.qa_ack_deadline = None
        self.qa_ack_peer = None
        self.qa_acks = []
        self.peer = None
        self.blocked_at = None
        self.itineraries = SchedulePlans()
        self.agreements = NegotiatedPlans() if require_agreement else None
        self.stopped_task = None
        self.last_dispatched = None
        self.handoff_on_plan_change = handoff_on_plan_change or require_agreement
        self.motion_plan = None
        if timed:
            self.plans = self.create_publisher(ItinerarySet, f'/{name}/l2_itinerary', 10)
            qos = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE)
            for message_type, suffix in ((ItinerarySet, 'set'), (ItineraryDelay, 'delay'),
                                         (ItineraryClear, 'clear')):
                self.create_subscription(message_type, f'/rmf_traffic/itinerary_{suffix}',
                                         self.on_itinerary, qos)
            if self.agreements is not None:
                for message_type, suffix, callback in (
                    (NegotiationNotice, 'notice', self.on_negotiation_notice),
                    (NegotiationConclusion, 'conclusion', self.agreements.conclusion),
                    (NegotiationAck, 'ack', self.on_negotiation_ack),
                ):
                    self.create_subscription(message_type, f'/rmf_traffic/negotiation_{suffix}',
                                             callback, qos)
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

    def on_negotiation_notice(self, message):
        self.agreements.notice(message)
        if self.motion is None or self.motion.stopping or self.update_handle is None:
            return
        handle = self.update_handle.more()
        if handle is None:
            return
        participant = handle.unstable_get_participant().id
        if (participant in message.participants
                and self.agreements.latest.get(participant) == message.conflict_version
                and not self.agreements.approved_pair(participant, self.itineraries.set_versions)):
            self.stop_motion(self.motion, 'rmf_replacement')

    def on_negotiation_ack(self, message):
        for ack in message.acknowledgments:
            if (self.qa_ack_deadline is not None and time.monotonic() < self.qa_ack_deadline
                    and ack.participant == self.qa_ack_peer):
                self.qa_acks.append((message.conflict_version, ack))
                self.get_logger().info(f'QA_ACK_HELD conflict={message.conflict_version} participant={ack.participant}')
                continue
            self.agreements.acknowledge_entry(message.conflict_version, ack)

    def release_qa_acks(self):
        if self.qa_ack_deadline is None or time.monotonic() < self.qa_ack_deadline:
            return
        self.qa_ack_deadline = None
        for conflict, ack in self.qa_acks:
            self.agreements.acknowledge_entry(conflict, ack)
            self.get_logger().info(f'QA_ACK_RELEASED conflict={conflict} participant={ack.participant}')
        self.qa_acks.clear()

    def on_itinerary(self, message):
        plan = self.itineraries.apply(message)
        if plan is None or self.update_handle is None:
            return
        handle = self.update_handle.more()
        if handle is None or handle.unstable_get_participant().id != message.participant:
            return
        if (self.handoff_on_plan_change and self.motion is not None
                and self.motion_plan is not None and plan.plan != self.motion_plan):
            # Let the old Action confirm its stop before publishing the new route
            # to the motion server. Otherwise its itinerary listener can abort
            # the Action before the EFC stop reaches this executor.
            self.stop_motion(self.motion, 'rmf_replacement')
            return
        if self.agreements is not None and plan.itinerary and not self.agreements.approved_pair(
            message.participant, self.itineraries.set_versions
        ):
            return
        self.plans.publish(plan)

    def navigate(self, destination, execution):
        self.get_logger().info(f"RMF_WAYPOINT index={destination.graph_index} xy={destination.xy}")
        if not execution.okay() or (
            self.last_dispatched is not None and self.last_dispatched.is_same(execution.identifier)
        ):
            return
        motion = self.motion
        handle = self.update_handle.more()
        task_id = handle.current_task_id()
        plan_id = handle.unstable_get_participant().current_plan_id if self.agreements is not None else None
        if motion is not None and motion.execution.identifier.is_same(execution.identifier):
            return
        if self.pending is not None and self.pending[1].identifier.is_same(execution.identifier):
            return
        self.pending = None
        if self.replacement is not None and self.replacement[2] == task_id:
            if self.replacement[1].identifier.is_same(execution.identifier):
                return
            self.replacement = (destination, execution, task_id, self.replacement[3], plan_id)
            return
        if ((motion is not None and motion.task_id == task_id)
                or (self.stopped_task is not None and self.stopped_task == task_id)):
            # RMF may deliver the approved plan before the old Action result.
            self.replacement = (destination, execution, task_id, time.monotonic(), plan_id)
            self.replacement_pose = None
            self.settle_after = None
            if motion is not None:
                self.stop_motion(motion, 'rmf_replacement')
            return
        self.dispatch_navigation(destination, execution, plan_id)

    def dispatch_navigation(self, destination, execution, plan_id):
        if self.timed and execution.okay() and (
            self.agreements is not None or math.dist(self.pose[:2], destination.xy) > 0.13
        ):
            task_id = self.update_handle.more().current_task_id()
            self.pending = (destination, execution, task_id, time.monotonic(), False)
            self.pending_plan_id = plan_id
            self.blocked_at = None
        else:
            super().navigate(destination, execution)

    def stop_motion(self, motion, reason):
        if self.handoff_on_plan_change and reason in {'rmf_stop', 'rmf_replacement'}:
            if not motion.stopping:
                self.settle_after = None
            self.stopped_task = motion.task_id
        super().stop_motion(motion, reason)

    def on_result(self, motion, future):
        if self.handoff_on_plan_change and self.motion is motion and motion.stopping:
            error = future.exception()
            if error is None and future.result().status not in {
                GoalStatus.STATUS_SUCCEEDED, GoalStatus.STATUS_CANCELED, GoalStatus.STATUS_ABORTED
            }:
                self.get_logger().warning('Replacement blocked: old Action terminal status unconfirmed')
                return
        super().on_result(motion, future)

    def dispatch_replacement(self):
        if self.replacement is None:
            return
        destination, execution, task_id, queued, plan_id = self.replacement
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
        if self.settle_after is None:
            self.settle_after = time.monotonic()
            return
        if self.pose_received <= self.settle_after:
            return
        current = (self.last_stamp_ns, self.pose[:2])
        previous = self.replacement_pose
        if previous is None or math.dist(previous[1], current[1]) > 0.025:
            self.replacement_pose = current
            return
        if current[0] - previous[0] < 200_000_000:
            return
        self.replacement = None
        self.stopped_task = None
        self.get_logger().info(
            f'REPLAN_RESUME task={task_id} after_terminal_and_stationary_pose '
            f'pose_stamps={previous[0]},{current[0]} drift={math.dist(previous[1], current[1]):.6f}'
        )
        self.dispatch_navigation(destination, execution, plan_id)

    def dispatch_pending(self):
        if self.pending is None:
            return
        destination, execution, task_id, since, reported = self.pending
        handle = self.update_handle.more()
        if not execution.okay() or handle.current_task_id() != task_id:
            self.pending = None
            return
        start = self.pose[:2]
        participant = handle.unstable_get_participant()
        plan = self.itineraries.plans.get(participant.id)
        if self.agreements is not None and self.pending_plan_id != participant.current_plan_id:
            self.pending = None
            self.get_logger().warning(f'STALE_MOVE task={task_id} callback_plan={self.pending_plan_id} '
                                      f'current_plan={participant.current_plan_id}')
            return
        departure = None
        revision = self.itineraries.set_versions.get(participant.id)
        approved = self.agreements is None or self.agreements.approved_pair(participant.id, self.itineraries.set_versions)
        if approved and plan is not None and plan.plan == participant.current_plan_id:
            segment = trajectory_segment(plan, LEVEL, start, destination.xy)
            departure = segment[0].time if segment else None
            if departure is None and math.dist(start, destination.xy) <= 0.13:
                departure = next((point.time for route in plan.itinerary if route.map == LEVEL
                                  for point in route.trajectory.waypoints
                                  if math.dist(point.position[:2], destination.xy) <= 0.13), None)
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
                self.pending = (destination, execution, task_id, since, True)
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
        if self.agreements is not None:
            self.get_logger().info(
                f'APPROVED_MOVE task={task_id} plan={plan.plan} set={revision} '
                f'target={tuple(float(value) for value in destination.xy)}'
            )
        self.plans.publish(plan)
        super().navigate(destination, execution)
        if self.motion is not None and self.motion.execution.identifier.is_same(execution.identifier):
            self.motion_plan = plan.plan
            if self.agreements is not None:
                self.last_dispatched = execution.identifier

    def peer_clear(self, start, target):
        peer = self.peer
        return (peer.pose is not None and time.monotonic() - peer.pose_received <= peer.pose_timeout
                and peer.motion is None
                and point_segment_distance(peer.pose[:2], start, target) >= 1.34)

    def enrollment_ready(self):
        return (not self.shutting_down and time.monotonic() - self.pose_received <= self.pose_timeout
                and self.action.server_is_ready())

    def enroll(self):
        import numpy as np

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

    def tick(self):
        if self.update_handle is None:
            if self.agreements is not None or not self.enrollment_ready():
                return
            self.enroll()
            self.get_logger().info(f'REGISTERED {self.name}')
        super().tick()
        if self.update_handle.more() is None:
            return
        self.release_qa_acks()
        self.dispatch_replacement()
        self.dispatch_pending()


def main():
    server_uri = sys.argv[1]
    paths = Path(__file__).parent / 'config'
    bidirectional = '--bidirectional' in sys.argv[2:]
    graph = 'bidirectional.yaml' if bidirectional else (
        'junction.yaml' if '--junction' in sys.argv[2:] else 'graph.yaml'
    )
    fleet_config = 'bidirectional_fleet.yaml' if bidirectional else 'fleet.yaml'
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    config = EFC.FleetConfiguration.from_config_files(
        str(paths / fleet_config), str(paths / graph), server_uri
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
            robot = Robot(name, config, fleet, bidirectional or '--timed' in sys.argv[2:],
                          require_agreement=bidirectional,
                          handoff_on_plan_change='--negotiate' in sys.argv[2:])
            robots.append(robot)
            executor.add_node(robot)
        def set_closed(request, response):
            update = fleet.more()
            operation = update.close_lanes if request.data else update.open_lanes
            operation([4, 5, 6, 7])
            response.success = True
            return response

        robots[0].create_service(SetBool, '/l2/test_central_closure', set_closed)
        if bidirectional:
            def enroll_pair():
                if all(robot.enrollment_ready() for robot in robots):
                    timer.cancel()
                    for robot in robots:
                        robot.enroll()
                    for robot in robots:
                        robot.get_logger().info(f'REGISTERED {robot.name}')

            timer = robots[0].create_timer(0.1, enroll_pair)
            pair_submitted = False

            def request_pair(_request, response):
                nonlocal pair_submitted
                if pair_submitted or any(not robot.available or robot.update_handle.more().current_task_id()
                       for robot in robots):
                    response.message = 'requires two commissioned idle robots and a fresh fixture'
                    return response
                pair_submitted = True
                start = time.time_ns() // 1_000_000
                for index, robot in enumerate(robots, 1):
                    request = {
                        'category': 'compose',
                        'description': {'category': 'go_to_place', 'phases': [{'activity': {
                            'category': 'go_to_place',
                            'description': {'one_of': [{'waypoint': f'r{index}_goal'}]},
                        }}]},
                        'unix_millis_earliest_start_time': start,
                    }
                    robot.update_handle.more().submit_direct_request(
                        request, f'bidirectional-{robot.name}',
                        lambda reply, name=robot.name: robots[0].get_logger().info(
                            f'PAIR_RESPONSE {name} success={reply.get("success")}'),
                    )
                response.success = True
                return response

            robots[0].create_service(SetBool, '/l2/test_bidirectional_pair', request_pair)
            if '--moving-replan' in sys.argv[2:]:
                from conflict_fixture import inject_moving_conflict

                injected = False
                stubborn = []

                def conflict_while_moving(_request, response):
                    nonlocal injected
                    if injected or any(not robot.available or robot.motion is None
                                       or robot.motion.handle is None or robot.motion.stopping
                                       for robot in robots):
                        response.message = 'requires two active MoveTo Actions'
                        return response
                    injected = True
                    if '--moving-reject' in sys.argv[2:]:
                        stubborn.extend(robot.update_handle.more().unstable_be_stubborn() for robot in robots)
                    if '--moving-ack-delay' in sys.argv[2:]:
                        peer_id = robots[1].update_handle.more().unstable_get_participant().id
                        for robot in robots:
                            robot.qa_ack_deadline = time.monotonic() + 2.5
                            robot.qa_ack_peer = peer_id
                    if '--moving-lane-close' in sys.argv[2:]:
                        fleet.more().close_lanes([4, 5, 6, 7])
                        robots[0].get_logger().info('QA_LANE_CLOSED lanes=4,5,6,7')
                    inject_moving_conflict(adapter, robots)
                    response.success = True
                    return response

                robots[0].create_service(SetBool, '/l2/test_moving_conflict', conflict_while_moving)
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
