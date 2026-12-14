"""Strict schedule authorization for a two-robot itinerary execution backend."""
import json
import math
import time
from dataclasses import dataclass, replace
from uuid import uuid4

from rclpy.qos import QoSProfile
from std_msgs.msg import String
from unique_identifier_msgs.msg import UUID
from rmf_traffic_msgs.msg import (
    ItineraryClear, ItineraryDelay, ItinerarySet, NegotiationAck,
    NegotiationConclusion, NegotiationNotice,
)

from repair_rmf import ownership
from repair_rmf.schedule_gate import NegotiatedPlans, SchedulePlans, trajectory_segment


@dataclass
class PendingMove:
    destination: object
    execution: object
    task_id: str
    plan_id: int
    queued: float
    waiting: bool = False


def path_deviation(pose, waypoints):
    """XY distance to the authorized polyline, including zero-length waits."""
    x, y = pose[:2]
    points = [point['pose'][:2] for point in waypoints]
    if not points or not all(math.isfinite(value) for point in [(x, y), *points] for value in point):
        return math.inf
    nearest = math.dist((x, y), points[0])
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        if length_sq:
            fraction = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length_sq))
            nearest = min(nearest, math.hypot(x - ax - fraction * dx, y - ay - fraction * dy))
    return nearest


class StrictTraffic:
    def __init__(self, node, name):
        super().__init__(node, name)
        self.pending = None
        self.stop_unconfirmed = False
        self.stopped_task = None
        self.settle_after = None
        self.settle_after_ros_ns = None
        self.stationary_pose = None
        self.last_dispatched = None
        self.motion_plan = None
        self.itineraries = SchedulePlans()
        self.agreements = NegotiatedPlans()
        self.plans = node.create_publisher(ItinerarySet, f'/{name}/l2_itinerary', 10)
        self.commands = None
        if node.require_l2_command:
            self.session = uuid4().hex
            self.command_sequence = 0
            self.command_sent_at = 0.0
            self.commands = node.create_publisher(String, f'/{name}/l2_command', 10)
        qos = QoSProfile(depth=100)
        for message_type, topic, callback in (
            (ItinerarySet, 'itinerary_set', self.on_itinerary),
            (ItineraryDelay, 'itinerary_delay', self.on_itinerary),
            (ItineraryClear, 'itinerary_clear', self.on_itinerary),
            (NegotiationNotice, 'negotiation_notice', self.on_negotiation_notice),
            (NegotiationConclusion, 'negotiation_conclusion', self.agreements.conclusion),
            (NegotiationAck, 'negotiation_ack', self.on_negotiation_ack),
        ):
            node.create_subscription(message_type, f'/rmf_traffic/{topic}', callback, qos)

    def backend_ready(self):
        # The strict backend must consume the authorized path, including waits.
        publisher = self.plans if self.commands is None else self.commands
        return self.node.schedule_ready and super().backend_ready() and publisher.get_subscription_count() > 0

    def invalidate_schedule(self):
        # Negotiation messages do not carry a Schedule UUID. Retire this session's approvals.
        self.pending = None
        self.itineraries = SchedulePlans()
        self.agreements = NegotiatedPlans()
        handle = self.update_handle.more() if self.update_handle else None
        if self.motion is not None:
            self.stop_motion(self.motion, 'schedule_lost')
        if handle is not None and handle.current_task_id():
            self.cancel_task(handle.current_task_id(), 'schedule_lost')

    def participant(self):
        handle = self.update_handle.more() if self.update_handle else None
        return handle.unstable_get_participant() if handle is not None else None

    def on_negotiation_notice(self, message):
        self.agreements.notice(message)
        participant = self.participant()
        if self.motion and not self.motion.stopping and participant is not None:
            if (participant.id in message.participants
                    and self.agreements.latest.get(participant.id) == message.conflict_version
                    and not self.agreements.approved_pair(participant.id, self.itineraries.set_versions)):
                self.stop_motion(self.motion, 'rmf_replacement')

    def on_negotiation_ack(self, message):
        self.agreements.acknowledge(message)

    def on_itinerary(self, message):
        if not self.node.schedule_ready:
            return
        plan = self.itineraries.apply(message)
        participant = self.participant()
        if plan is None or participant is None or participant.id != message.participant:
            return
        revision = self.itineraries.set_versions.get(participant.id)
        if self.motion and (plan.plan != self.motion_plan or not plan.itinerary
                            or (self.motion.command is not None
                                and self.motion.command['set_revision'] != revision)):
            self.stop_motion(self.motion, 'rmf_replacement')
            return
        if plan.itinerary and self.agreements.approved_pair(participant.id, self.itineraries.set_versions):
            self.plans.publish(plan)

    def navigate(self, destination, execution):
        if not self.node.schedule_ready or not execution.okay():
            return
        if self.last_dispatched is not None and self.last_dispatched.is_same(execution.identifier):
            return
        if self.pending is not None and self.pending.execution.identifier.is_same(execution.identifier):
            return
        handle = self.update_handle.more()
        task_id = handle.current_task_id()
        if not task_id:
            return
        if self.motion is not None:
            if self.motion.task_id != task_id:
                super().navigate(destination, execution)
                return
            self.stop_motion(self.motion, 'rmf_replacement')
        self.pending = PendingMove(
            destination, execution, task_id, self.participant().current_plan_id, time.monotonic(),
        )

    def stop_motion(self, motion, reason):
        if not motion.stopping:
            self.stop_unconfirmed = True
            self.stopped_task = motion.task_id
            self.settle_after = None
            self.stationary_pose = None
            if motion.command is not None:
                command = {key: motion.command[key]
                           for key in ('version', 'session', 'booking', 'robot', 'goal_uuid', 'schedule_id')}
                try:
                    self.commands.publish(String(data=json.dumps(dict(command, kind='revoke'))))
                except Exception as error:
                    self.get_logger().error(f'Itinerary revoke publication failed: {error}')
        super().stop_motion(motion, reason)

    def send_goal(self, motion, goal, approved_segment):
        if self.commands is None:
            return super().send_goal(motion, goal, approved_segment)
        goal_id = uuid4()
        issued = self.get_clock().now().nanoseconds
        self.command_sequence += 1
        motion.command = dict(approved_segment, version=1, kind='authorize',
                              session=self.session, booking=motion.task_id,
                              robot=self.name, goal_uuid=goal_id.hex, target=motion.target,
                              schedule_id=self.node.schedule_uuid, command_sequence=self.command_sequence,
                              issued_ros_ns=issued, start_by_ros_ns=issued + 1_000_000_000)
        self.publish_command(motion)
        return self.action.send_goal_async(goal, goal_uuid=UUID(uuid=list(goal_id.bytes)))

    def publish_command(self, motion):
        self.commands.publish(String(data=json.dumps(motion.command, allow_nan=False)))
        self.command_sent_at = time.monotonic()

    def confirm_stop(self):
        if not self.stop_unconfirmed or self.motion is not None:
            return
        now = time.monotonic()
        if self.settle_after is None or now - self.pose_received > self.pose_timeout:
            self.settle_after = now
            self.settle_after_ros_ns = self.get_clock().now().nanoseconds
            self.stationary_pose = None
            return
        tf = getattr(self, 'tf', None)
        if tf is not None and (tf.moving() or tf.odom_advanced <= self.settle_after):
            self.stationary_pose = None
            return
        if self.pose_received <= self.settle_after:
            return
        previous = self.stationary_pose
        current = (self.last_stamp_ns, self.pose, self.pose_received)
        if previous is None:
            self.stationary_pose = current
            return
        drift = math.dist(previous[1][:2], current[1][:2])
        turn = abs(math.remainder(current[1][2] - previous[1][2], 2 * math.pi))
        if drift > 0.025 or turn > 0.025:
            self.stationary_pose = current
            return
        if current[0] - previous[0] < 200_000_000 or current[2] - previous[2] < 0.2:
            return
        self.stop_unconfirmed = False
        self.get_logger().info(
            f'REPLAN_RESUME task={self.stopped_task} after_terminal_and_stationary_pose '
            f'pose_stamps={previous[0]},{current[0]} drift={drift:.6f} '
            f'after_ros_ns={self.settle_after_ros_ns}'
        )

    def dispatch_pending(self):
        move = self.pending
        if move is None:
            return
        handle = self.update_handle.more()
        participant = self.participant()
        if not move.execution.okay() or handle.current_task_id() != move.task_id:
            self.pending = None
            return
        if move.plan_id != participant.current_plan_id:
            self.pending = None
            self.get_logger().warning(f'STALE_MOVE task={move.task_id} callback_plan={move.plan_id} '
                                      f'current_plan={participant.current_plan_id}')
            return
        if time.monotonic() - move.queued > self.goal_timeout:
            self.pending = None
            self.cancel_task(move.task_id, 'schedule_or_stop_unconfirmed')
            return
        if not self.available or self.motion is not None or self.stop_unconfirmed:
            return
        if not self.agreements.approved_pair(participant.id, self.itineraries.set_versions):
            return
        plan = self.itineraries.plans.get(participant.id)
        if plan is None or plan.plan != move.plan_id:
            return
        destination = move.destination
        start = self.pose[:2]
        segment = trajectory_segment(
            plan, destination.map, start, destination.xy,
            start_yaw=self.pose[2] if self.commands is not None else None,
        )
        if segment is None and math.dist(start, destination.xy) <= 0.13:
            segment = next(([point] for route in plan.itinerary if route.map == destination.map
                            for point in route.trajectory.waypoints
                            if math.dist(point.position[:2], destination.xy) <= 0.13), None)
        if not segment:
            return
        departure = segment[0].time
        now_ros_ns = self.get_clock().now().nanoseconds
        if now_ros_ns < departure:
            if not move.waiting:
                self.get_logger().info(
                    f'RMF_PLANNED_WAIT participant={participant.id} plan={plan.plan} '
                    f'until_ns={departure} ros_ns={now_ros_ns}'
                )
                self.pending = replace(move, waiting=True)
            return
        if self.commands is not None:
            # Check the unchanged Schedule window before assigning a new Action UUID.
            for begin, end in zip(segment, segment[1:]):
                if end.time > now_ros_ns:
                    break
                stationary = math.dist(begin.position[:2], end.position[:2]) <= 1e-6
                turn = abs(math.remainder(end.position[2] - begin.position[2], math.tau))
                observed = (math.dist(start, end.position[:2]) <= 0.10
                            and abs(math.remainder(self.pose[2] - end.position[2], math.tau)) <= 0.12)
                if stationary and (turn <= 0.03 or observed):
                    continue
                self.pending = None
                self.get_logger().warning(
                    f'EXPIRED_APPROVED_MOVE task={move.task_id} plan={plan.plan} '
                    f'end_ns={end.time} ros_ns={now_ros_ns}; requesting RMF replan'
                )
                handle.replan()
                return
        self.pending = None
        if move.waiting:
            self.get_logger().info(
                f'RMF_PLANNED_RESUME participant={participant.id} plan={plan.plan} ros_ns={now_ros_ns}'
            )
        revision = self.itineraries.set_versions[participant.id]
        approved_segment = None
        if self.commands is not None:
            approved_segment = dict(
                participant=participant.id, plan=plan.plan, set_revision=revision,
                itinerary_version=plan.itinerary_version, map=destination.map,
                waypoints=[dict(ros_ns=p.time, pose=list(p.position)) for p in segment],
            )
            if path_deviation(self.pose, approved_segment['waypoints']) > self.node.l2_path_tolerance:
                self.cancel_task(move.task_id, 'itinerary_path_deviation')
                return
        self.get_logger().info(
            f'APPROVED_MOVE task={move.task_id} plan={plan.plan} set={revision} '
            f'target={tuple(float(value) for value in destination.xy)}'
        )
        self.plans.publish(plan)
        super().navigate(destination, move.execution, approved_segment=approved_segment)
        if self.motion is not None:
            self.motion_plan = plan.plan
            self.last_dispatched = move.execution.identifier

    def tick(self):
        super().tick()
        motion = self.motion
        if (motion is not None and not motion.stopping and motion.command is not None
                and path_deviation(self.pose, motion.command['waypoints']) > self.node.l2_path_tolerance):
            self.fail(motion, 'itinerary_path_deviation')
        if (motion is not None and not motion.stopping and motion.command is not None
                and time.monotonic() - self.command_sent_at >= 0.2):
            allowed, reason = ownership.owned(
                self.node.ownership_db, motion.task_id, self.name,
                started_at=self.node.ownership_started_at)
            if not allowed:
                self.fail(motion, reason.split(':')[0])
            elif self.node.schedule_ready:
                self.publish_command(motion)
        self.confirm_stop()
        if self.pending is not None and time.monotonic() - self.pose_received > self.pose_timeout:
            move, self.pending = self.pending, None
            if move.execution.okay():
                self.cancel_task(move.task_id, 'stale_pose')
        if self.participant() is not None:
            self.dispatch_pending()
