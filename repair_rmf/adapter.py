import json
import math
import os
import queue
import time
from dataclasses import dataclass
from datetime import timedelta

import numpy as np
import rclpy
import rmf_adapter
import yaml
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.action import ActionClient
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from rclpy.signals import SignalHandlerOptions
from repair_interfaces.action import MoveTo
from rmf_traffic_msgs.msg import ScheduleIdentity

from std_msgs.msg import String

from repair_rmf import ownership, tf_pose
from repair_rmf.traffic import StrictTraffic
from repair_rmf.zone_lanes import ZoneLanes

EFC = rmf_adapter.easy_full_control
LEVEL = 'L1'
SCHEDULE_STARTUP = '/rmf_traffic/schedule_startup'
POSE_TOLERANCE_M = 0.12
YAW_TOLERANCE_RAD = 0.12
REPLACE_TIMEOUT_SEC = 15.0  # 교체 전 이전 MoveTo 종결을 기다리는 한도


MOVE_MODES = ('TRANSIT', 'WAIT', 'FINAL')


def move_mode(enabled, kind=None):
    """MoveTo.mode. 끔 = '' (기존 동작). 켬 = kind(TRANSIT/WAIT/FINAL), 구분 정보가 없으면 FINAL.

    RMF EasyFullControl 의 Destination/CommandExecution 에서 경유·대기·최종을 구분하는
    필드를 확인하지 못해 navigate() 는 kind 를 넘기지 않고 FINAL 로 둔다.
    """
    if not enabled:
        return ''
    return kind if kind in MOVE_MODES else 'FINAL'


def classify_move(name, final):
    """destination.name 이 최종 목적지와 다르면 TRANSIT. 이름·최종 목적지 불명이면 FINAL.

    같은 이름을 경유하는 경우는 구분할 수 없어 FINAL 이 된다. WAIT 는 navigate 가 오지 않는다.
    """
    return 'TRANSIT' if name and final and name != final else 'FINAL'


@dataclass
class Motion:
    execution: object
    task_id: str
    target: tuple
    expires: float
    handle: object = None
    result: object = None
    stopping: bool = False
    command: dict | None = None


def tf_detail(state):
    """Values behind a stale verdict, for diagnosis only."""
    now = state.wall()

    def fmt(value):
        return 'none' if value is None or not math.isfinite(value) else f'{value:.3f}'

    age = None if state.clock is None or state.stamp is None else state.clock - state.stamp
    return (f'tf_stamp={fmt(state.stamp)} sim_now={fmt(state.clock)} age={fmt(age)} '
            f'wall_since_clock={fmt(now - state.clock_wall)} wall_since_tf={fmt(now - state.advanced)}')


class RobotUnit:
    """One robot's pose, activity and Action ownership. The ROS executor owns all mutable state."""

    def __init__(self, node, name):
        self.node, self.name = node, name
        self.logger = node.get_logger().get_child(name)
        self.inbox = queue.SimpleQueue()
        self.motion = None
        self.pending = None  # (destination, execution, task_id, deadline) after a same-task replan
        self.update_handle = None
        self.pose = None
        self.pose_received = -math.inf
        self.last_stamp_ns = -1
        self.available = False
        self.dispatched = False  # L3-B: RMF Dispatcher 입찰 참가 (accept_dispatched_tasks)
        self.observe_applied = False
        self.reported_offline = False
        self.stale_reason = ''
        self.tf = None
        self.robot_config = node.config.get_known_robot_configuration(name)
        if self.robot_config is None:
            raise RuntimeError(f'{name} missing from fleet configuration')
        self.action = ActionClient(node, MoveTo, f'/{name}/move_to')
        if node.pose_source == 'tf':
            self.tf = tf_pose.attach(node, name, require_odom=True)
        else:
            node.create_subscription(
                PoseWithCovarianceStamped, f'/{name}/amcl_pose', self.on_pose, 10
            )

    # settings and ROS facilities shared by the fleet
    fleet = property(lambda self: self.node.fleet)
    soc = property(lambda self: self.node.soc)
    pose_timeout = property(lambda self: self.node.pose_timeout)
    goal_timeout = property(lambda self: self.node.goal_timeout)
    observe_only = property(lambda self: self.node.observe_only)
    shutting_down = property(lambda self: self.node.shutting_down)

    def get_logger(self):
        return self.logger

    def get_clock(self):
        return self.node.get_clock()

    def backend_ready(self):
        return self.action.server_is_ready()

    def other_robot_moving(self):
        return any(u is not self and u.motion for u in self.node.units)

    def on_pose(self, msg):
        stamp_ns = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        age = (self.get_clock().now().nanoseconds - stamp_ns) / 1e9
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        values = (p.x, p.y, q.x, q.y, q.z, q.w)
        if (
            msg.header.frame_id != 'map'
            or stamp_ns <= self.last_stamp_ns
            or not -0.2 <= age <= self.pose_timeout
            or not all(math.isfinite(value) for value in values)
            or abs(math.hypot(q.x, q.y, q.z, q.w) - 1.0) > 0.02
        ):
            return
        yaw = math.atan2(
            2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)
        )
        self.last_stamp_ns = stamp_ns
        self.pose_received = time.monotonic()
        self.pose = (p.x, p.y, yaw)

    def tick(self):
        now = time.monotonic()
        if self.tf:
            reason = ('clock_reset' if self.node.sim_time and self.tf.clock_epoch
                      else self.tf.stale_reason())
            if reason != self.stale_reason:
                self.stale_reason = reason
                detail = f' {tf_detail(self.tf)}' if reason else ''
                self.get_logger().info(f'TF_POSE {reason or "fresh"}{detail} robot={self.name}')
            if reason:
                self.pose_received = -math.inf
            else:
                self.pose = self.tf.pose
                self.pose_received = self.tf.advanced
                self.last_stamp_ns = round(self.tf.stamp * 1e9)
        ready = (
            not self.shutting_down
            and now - self.pose_received <= self.pose_timeout
            and self.backend_ready()
        )
        fresh = self.pose is not None and now - self.pose_received <= self.pose_timeout
        state = EFC.RobotState(LEVEL, np.array(self.pose), self.soc) if fresh else None
        if self.update_handle is None:
            if not ready:
                return
            callbacks = EFC.RobotCallbacks(
                lambda destination, execution: self.inbox.put(
                    ('navigate', destination, execution)
                ),
                lambda activity: self.inbox.put(('stop', activity, None)),
                lambda category, _description, execution: self.inbox.put(
                    ('unsupported', category, execution)
                ),
            )
            self.update_handle = self.fleet.add_robot(
                self.name, state, self.robot_config, callbacks
            )
            if self.update_handle is None:
                self.get_logger().error('Robot enrollment rejected')
                return
            self.get_logger().info(f'REGISTERED {self.name} pose={self.pose} soc={self.soc:.2f}')
        if self.update_handle.more() is None:
            return  # enrollment completes on an RMF thread
        if self.observe_only and not self.observe_applied:
            self.observe_applied = True
            self.set_available(False)
            self.get_logger().info('OBSERVE_ONLY: MoveTo goal 을 보내지 않음')
        self.sync_pose_status(fresh)
        if self.motion and not self.motion.stopping:
            if not ready:
                self.fail(self.motion, 'stale_pose' if not fresh else 'action_unavailable')
            elif now >= self.motion.expires:
                self.fail(self.motion, 'goal_timeout')
        accepting = ready and not self.observe_only and not (self.motion and self.motion.stopping)
        accepting = accepting and not getattr(self, 'stop_unconfirmed', False)
        if accepting != self.available or (accepting and self.dispatch_allowed()) != self.dispatched:
            self.set_available(accepting)
        # Handles received from RMF threads are consumed only by this executor.
        while not self.inbox.empty():
            kind, data, execution = self.inbox.get_nowait()
            if kind == 'navigate':
                self.navigate(data, execution)
            elif kind == 'stop':
                if self.motion and self.motion.execution.identifier.is_same(data):
                    self.stop_motion(self.motion, 'rmf_stop')
                if self.pending and self.pending[1].identifier.is_same(data):
                    self.pending = None
            else:
                self.get_logger().error(f'Unsupported custom action: {data}')
                self.cancel_task(self.update_handle.more().current_task_id(), 'unsupported_action')
        self.start_pending(now)
        motion = self.motion
        if motion and motion.result and not motion.stopping and fresh:
            x, y, yaw = self.pose
            goal_x, goal_y, goal_yaw = motion.target
            if (
                math.hypot(x - goal_x, y - goal_y) <= POSE_TOLERANCE_M
                and abs(math.remainder(yaw - goal_yaw, 2 * math.pi)) <= YAW_TOLERANCE_RAD
                and motion.execution.okay()
            ):
                self.update_handle.update(state, motion.execution.identifier)
                self.motion = None
                motion.execution.finished()
                self.get_logger().info(f'MOVE_COMPLETE task={motion.task_id} pose={self.pose}')
        if state is not None:
            activity = self.motion.execution.identifier if self.motion and not self.motion.stopping else None
            self.update_handle.update(state, activity)

    def start_pending(self, now):
        """Send the replacement only after the previous Action reached a terminal state."""
        if self.pending is None:
            return
        destination, execution, task_id, deadline = self.pending
        if self.motion is None and self.available:
            self.pending = None
            if self.update_handle.more().current_task_id() == task_id:
                self.navigate(destination, execution)
        elif now >= deadline:
            # The unconfirmed previous motion keeps its slot; only the task is given up.
            self.pending = None
            self.cancel_task(task_id, 'replace_stop_timeout')

    def sync_pose_status(self, fresh):
        """RMF keeps republishing the last location with a new time, so mark it unusable."""
        if fresh != self.reported_offline:
            return  # already in the matching state
        self.reported_offline = not fresh
        self.update_handle.more().override_status(None if fresh else 'offline')
        self.get_logger().warning(f'POSE_STATUS {"restored" if fresh else "offline (stale pose)"}')

    def dispatch_allowed(self):
        """L3-B: accept_dispatched_tasks:=true 이고 관제가 보낸 최근 dispatch_eligible 에 이 로봇이 있을 때만."""
        return getattr(self.node, 'accept_dispatched', False) and self.name in getattr(self.node, 'dispatch_eligible', ())

    def set_available(self, available):
        self.available = available
        self.dispatched = available and self.dispatch_allowed()
        commission = self.update_handle.more().commission()
        commission.accept_dispatched_tasks = self.dispatched
        commission.accept_direct_tasks = available
        commission.perform_idle_behavior = False
        self.update_handle.more().set_commission(commission)
        self.get_logger().info(f'DIRECT_TASKS {"enabled" if available else "disabled"} '
                               f'DISPATCH {"enabled" if self.dispatched else "disabled"} robot={self.name}')

    def navigate(self, destination, execution, *, approved_segment=None):
        if not execution.okay():
            return
        task_id = self.update_handle.more().current_task_id()
        ledger = getattr(getattr(self, 'node', None), 'ownership_db', '')
        if ledger:
            allowed, reason = ownership.owned(
                ledger, task_id, self.name, started_at=self.node.ownership_started_at)
            if not allowed:
                self.get_logger().warning(f'REFUSED task={task_id} robot={self.name} {reason}')
                self.cancel_task(task_id, reason.split(':')[0])
                return
        if self.motion:
            if not self.motion.execution.identifier.is_same(execution.identifier):
                previous = self.motion
                if task_id == previous.task_id:
                    # Replan of the running task (e.g. after negotiation): keep the
                    # task, hold the newest activity until the previous goal ends.
                    deadline = (self.pending[3] if getattr(self, 'pending', None)
                                else time.monotonic() + REPLACE_TIMEOUT_SEC)
                    self.pending = (destination, execution, task_id, deadline)
                    self.stop_motion(previous, 'replaced')
                else:
                    self.fail(previous, 'overlapping_activity')
                    self.cancel_task(task_id, 'overlapping_activity')
            return
        if (not getattr(getattr(self, 'node', None), 'allow_concurrent', True)
                and self.other_robot_moving()):
            self.cancel_task(task_id, 'another_robot_moving')
            return
        target = tuple(float(value) for value in destination.position)
        if approved_segment is not None:
            # EFC's intermediate goal yaw may describe the next lane. The
            # authorized segment ends at the Schedule's arrival heading.
            target = (*target[:2], approved_segment['waypoints'][-1]['pose'][2])
        if (
            getattr(self, 'observe_only', False)
            or not self.available
            or destination.map != LEVEL
            or destination.dock is not None
            or destination.speed_limit is not None
            or len(target) != 3
            or not all(map(math.isfinite, target))
        ):
            self.cancel_task(task_id, 'invalid_or_unavailable_destination')
            return
        if getattr(self.node, 'require_move_permit', False):
            allowed, reason = ownership.consume_move_permit(
                ledger, task_id, self.name, self.node.ownership_started_at,
                self.pose, target, self.node.allow_concurrent,
            )
            if not allowed:
                self.get_logger().warning(f'REFUSED task={task_id} robot={self.name} {reason}')
                self.cancel_task(task_id, reason)
                return
        motion = Motion(execution, task_id, target, time.monotonic() + self.goal_timeout)
        self.motion = motion
        enabled = getattr(self.node, 'move_mode_enabled', False)
        kind = final = None
        name = getattr(destination, 'name', None)
        if enabled and ledger:
            final = ownership.final_destination(
                ledger, task_id, self.name, started_at=self.node.ownership_started_at)
            kind = classify_move(name, final)
        mode = move_mode(enabled, kind)
        goal = MoveTo.Goal(x=target[0], y=target[1], yaw=target[2], mode=mode)
        try:
            future = self.send_goal(motion, goal, approved_segment)
        except Exception as error:
            if motion.command is not None:
                self.fail(motion, 'goal_send_unknown')
            else:
                self.motion = None
                self.cancel_task(task_id, 'goal_send_error')
            self.get_logger().error(str(error))
            return
        self.get_logger().info(
            f'NAVIGATE task={task_id} target={target} name={name!r} final={final!r} mode={mode!r}')
        future.add_done_callback(lambda response: self.on_goal(motion, response))

    def send_goal(self, motion, goal, approved_segment):
        return self.action.send_goal_async(goal)

    def on_goal(self, motion, future):
        try:
            handle = future.result()
        except Exception as error:
            self.get_logger().error(f'Goal acceptance is unknown: {error}')
            # No handle is available to cancel. Keep the slot quarantined.
            self.fail(motion, 'goal_acceptance_unknown')
            return
        if not handle.accepted:
            if not motion.stopping:
                self.fail(motion, 'goal_rejected')
            if self.motion is motion:
                self.motion = None
            return
        motion.handle = handle
        self.get_logger().info(f'GOAL_ACCEPTED task={motion.task_id} uuid={bytes(handle.goal_id.uuid).hex()}')
        handle.get_result_async().add_done_callback(lambda result: self.on_result(motion, result))
        if motion.stopping or self.motion is not motion:
            self.request_action_cancel(motion)

    def on_result(self, motion, future):
        if self.motion is not motion:
            return
        try:
            response = future.result()
        except Exception as error:
            self.get_logger().error(f'Goal terminal state is unknown: {error}')
            self.fail(motion, 'goal_result_unknown')
            return
        self.get_logger().info(
            f'ACTION_RESULT task={motion.task_id} status={response.status} success={response.result.success}'
            + (f' uuid={motion.command["goal_uuid"]}' if motion.command is not None else '')
        )
        terminal = response.status in (
            GoalStatus.STATUS_SUCCEEDED, GoalStatus.STATUS_CANCELED, GoalStatus.STATUS_ABORTED
        )
        if motion.stopping:
            if terminal:
                self.motion = None
            else:
                self.get_logger().error('Stop unconfirmed: non-terminal result, keeping the slot')
        elif response.status == GoalStatus.STATUS_SUCCEEDED and response.result.success:
            motion.result = True
        elif terminal:
            self.fail(motion, 'move_to_failed')
            self.motion = None
        else:
            self.fail(motion, 'unknown_action_status')

    def request_action_cancel(self, motion):
        try:
            motion.handle.cancel_goal_async().add_done_callback(self.on_cancel_response)
        except Exception as error:
            self.get_logger().error(f'Action cancel request failed: {error}')

    def on_cancel_response(self, future):
        try:
            response = future.result()
            self.get_logger().info(
                f'ACTION_CANCEL_ACK accepted={bool(response.goals_canceling)}'
            )
        except Exception as error:
            self.get_logger().error(f'Action cancel acknowledgment unavailable: {error}')

    def stop_motion(self, motion, reason):
        if motion.stopping:
            return
        motion.stopping = True
        self.set_available(False)
        self.get_logger().warning(f'STOP reason={reason} task={motion.task_id}')
        if motion.result:
            self.motion = None  # Action terminal was already observed.
        elif motion.handle is not None:
            self.request_action_cancel(motion)

    def fail(self, motion, reason):
        if self.motion is motion and not motion.stopping:
            self.stop_motion(motion, reason)
            self.cancel_task(motion.task_id, reason)

    def cancel_task(self, task_id, reason):
        if not task_id:
            self.get_logger().error(f'No RMF task ID for {reason}')
            return
        self.update_handle.more().cancel_task(
            task_id, [reason],
            lambda accepted: self.get_logger().info(
                f'RMF_CANCEL task={task_id} reason={reason} accepted={accepted}'
            )
        )


FakeFleet = RobotUnit  # name used by the unit tests


class TrafficRobot(StrictTraffic, RobotUnit):
    pass


class FleetAdapter(Node):
    """One RMF fleet shared by the robots named in the `robots` parameter."""

    traffic_unit = TrafficRobot

    def __init__(self):
        super().__init__('repair_rmf_bridge')
        self.shutting_down = False
        self.graph_file = self.declare_parameter('graph_file', '').value
        self.fleet_file = self.declare_parameter('fleet_file', '').value
        self.server_uri = self.declare_parameter('server_uri', '').value or None
        self.soc = float(self.declare_parameter('fake_battery_soc', 1.0).value)
        self.pose_timeout = float(self.declare_parameter('pose_timeout_sec', 1.0).value)
        self.goal_timeout = float(self.declare_parameter('goal_timeout_sec', 12.0).value)
        self.observe_only = bool(self.declare_parameter('observe_only', False).value)
        self.move_mode_enabled = bool(self.declare_parameter('move_mode_enabled', False).value)
        self.allow_concurrent = bool(self.declare_parameter('allow_concurrent_motion', False).value)
        self.strict_traffic = bool(self.declare_parameter('strict_traffic', False).value)
        self.require_l2_command = self.declare_parameter('require_l2_command', False).value
        if self.require_l2_command and not self.strict_traffic:
            raise ValueError('require_l2_command requires strict_traffic')
        self.l2_path_tolerance = self.declare_parameter('l2_path_tolerance_m', 0.0).value
        if self.require_l2_command and not (
            math.isfinite(self.l2_path_tolerance) and self.l2_path_tolerance > 0.0
        ):
            raise ValueError('require_l2_command requires a positive l2_path_tolerance_m')
        self.ownership_db = self.declare_parameter('ownership_db', '').value
        if self.require_l2_command and not self.ownership_db:
            raise ValueError('require_l2_command requires ownership_db')
        self.require_move_permit = self.declare_parameter('require_move_permit', False).value
        if self.require_move_permit and (not self.ownership_db or self.strict_traffic):
            raise ValueError('require_move_permit requires ownership_db and direct (non-strict) motion')
        self.ownership_started_at = time.time()
        zone_lanes_file = self.declare_parameter('zone_lanes_file', '').value
        # L3-B (기본 꺼짐): RMF Dispatcher 입찰 · 관제가 /repair_rmf/dispatch_eligible 로 참가 로봇을 정한다
        self.accept_dispatched = bool(self.declare_parameter('accept_dispatched_tasks', False).value)
        self.dispatch_eligible = frozenset()
        if self.accept_dispatched and not self.ownership_db:
            raise ValueError('accept_dispatched_tasks requires ownership_db')
        names = [n.strip() for n in str(self.declare_parameter('robots', 'robot1').value).split(',') if n.strip()]
        self.pose_source = self.declare_parameter('pose_source', 'amcl').value
        if self.pose_source not in ('amcl', 'tf'):
            raise ValueError(f'pose_source must be amcl or tf: {self.pose_source}')
        self.sim_time = self.get_parameter('use_sim_time').value
        if self.sim_time and self.pose_source != 'tf':
            raise ValueError('use_sim_time requires pose_source:=tf and a shared ROS clock with Schedule')
        if self.require_move_permit and self.allow_concurrent:
            if self.pose_source != 'amcl':
                raise ValueError('partitioned permits require direct Fake AMCL motion')
            permit_status = self.create_publisher(String, '/repair_rmf/move_permit_adapter', 10)
            self.create_timer(0.5, lambda: permit_status.publish(
                String(data=os.path.realpath(self.ownership_db))),
                clock=Clock(clock_type=ClockType.STEADY_TIME))
        if self.strict_traffic and (len(names) != 2 or not self.allow_concurrent or self.observe_only):
            raise ValueError('strict_traffic requires two robots, allow_concurrent_motion and an itinerary backend')
        if not names or len(set(names)) != len(names):
            raise ValueError(f'Invalid robots parameter: {names}')
        if not 0.0 < self.soc <= 1.0 or not all(
            math.isfinite(value) and value > 0.0
            for value in (self.pose_timeout, self.goal_timeout)
        ):
            raise ValueError('Invalid fake battery or timeout configuration')
        self.config = EFC.FleetConfiguration.from_config_files(
            self.fleet_file, self.graph_file, self.server_uri
        )
        if self.config is None:
            raise RuntimeError('Unable to load fleet configuration and graph')
        self.adapter = rmf_adapter.Adapter.make(
            'repair_fleet_adapter', wait_time=timedelta(seconds=15)
        )
        if self.adapter is None:
            raise RuntimeError('RMF traffic schedule unavailable')
        if self.sim_time:
            self.adapter.node.use_sim_time()
        self.adapter.start()
        self.fleet = self.adapter.add_easy_fleet(self.config)
        if self.fleet is None:
            self.adapter.stop()
            raise RuntimeError('RMF rejected the fleet configuration')
        try:
            unit_type = self.traffic_unit if self.strict_traffic else RobotUnit
            self.units = [unit_type(self, name) for name in names]
            self.setup_zone_lanes(zone_lanes_file)
            if self.accept_dispatched:
                latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
                self.create_subscription(String, '/repair_rmf/dispatch_eligible', self.on_dispatch_eligible, latched)
        except Exception:
            self.adapter.stop()
            raise
        self.schedule_ready = False
        self.schedule_lost = False
        self.schedule_uuid = None
        self.schedule_writer = None
        if self.strict_traffic:
            latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self.create_subscription(ScheduleIdentity, SCHEDULE_STARTUP, self.on_schedule_startup, latched)
        # Process cancellations and freshness even while simulated ROS time is paused.
        self.create_timer(0.1, self.tick, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def on_dispatch_eligible(self, msg):
        """관제 스냅샷 {"seq": n, "eligible": [robot, ...]}. 없는 로봇 · 깨진 메시지는 입찰에서 뺀다 (fail-closed)."""
        try:
            data = json.loads(msg.data)
            eligible = frozenset(str(r) for r in data['eligible'])
        except (ValueError, KeyError, TypeError):
            eligible = frozenset()
        if eligible != self.dispatch_eligible:
            self.dispatch_eligible = eligible
            self.get_logger().info(f'DISPATCH_ELIGIBLE {sorted(eligible)}')

    def setup_zone_lanes(self, path):
        """'' = 끔. 관제의 구역 잠금 스냅샷을 받아 lane 을 닫고, 적용한 상태를 ack 로 알린다."""
        if not path:
            return
        with open(path) as mapping, open(self.graph_file) as graph:
            count = len(yaml.safe_load(graph)['levels'][LEVEL]['lanes'])
            self.zone_lanes = ZoneLanes(
                yaml.safe_load(mapping), count,
                lambda ids: self.fleet.more().close_lanes(ids), lambda ids: self.fleet.more().open_lanes(ids))
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.lane_ack = self.create_publisher(String, '/repair_rmf/lane_ack', latched)
        self.create_subscription(String, '/repair_rmf/zone_locks', self.on_zone_locks, latched)

    def on_zone_locks(self, msg):
        try:
            data = json.loads(msg.data)
            seq, locked = data['seq'], data['zones']
            if isinstance(locked, dict):
                if any(not isinstance(owner, str) or not owner for owner in locked.values()):
                    raise ValueError('invalid zone owner')
                locked = list(locked)
            if type(seq) is not int or not isinstance(locked, list) or any(
                not isinstance(zone, str) for zone in locked
            ):
                raise ValueError('invalid lock snapshot')
        except (ValueError, KeyError, TypeError):
            self.get_logger().error('Invalid zone lock message: lanes unchanged')
            return
        closed = self.zone_lanes.apply(locked)
        self.get_logger().info(f'ZONE_LANES locked={locked} closed={closed}')
        self.lane_ack.publish(String(data=json.dumps({'seq': seq, 'closed': closed})))

    def on_schedule_startup(self, message):
        if self.schedule_uuid is not None and self.schedule_uuid != message.node_uuid:
            self.quarantine_schedule()
        self.schedule_uuid = message.node_uuid

    def quarantine_schedule(self):
        if self.schedule_lost:
            return
        self.schedule_lost = True
        self.schedule_ready = False
        self.get_logger().error('SCHEDULE_QUARANTINE strict Adapter restart required')
        for unit in self.units:
            unit.invalidate_schedule()

    def tick(self):
        if self.strict_traffic and not self.schedule_lost:
            publishers = self.get_publishers_info_by_topic(SCHEDULE_STARTUP)
            writer = tuple(publishers[0].endpoint_gid) if len(publishers) == 1 else None
            if self.schedule_writer is not None and writer != self.schedule_writer:
                self.quarantine_schedule()
            elif writer is not None and self.schedule_uuid:
                self.schedule_writer = writer
                self.schedule_ready = True
        if self.strict_traffic and all(unit.update_handle is None for unit in self.units):
            now = time.monotonic()
            if not all(unit.backend_ready() and (
                (unit.tf.get() is not None and not (self.sim_time and unit.tf.clock_epoch))
                if unit.tf else now - unit.pose_received <= self.pose_timeout
            ) for unit in self.units):
                return
        for unit in self.units:
            unit.tick()


def spin(make_node, setup=None):
    import signal
    shutdown = False

    def request_shutdown(_signum, _frame):
        nonlocal shutdown
        shutdown = True

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)
    executor = rclpy.executors.SingleThreadedExecutor()
    node = None
    try:
        node = make_node()
        if setup is not None:
            setup(node)
        executor.add_node(node)
        while not shutdown and rclpy.ok():
            executor.spin_once(timeout_sec=0.2)
    finally:
        if node is not None:
            node.shutting_down = True
            for unit in node.units:
                if unit.motion:
                    unit.fail(unit.motion, 'shutdown')
            until = time.monotonic() + 3
            while any(u.motion for u in node.units) and time.monotonic() < until and rclpy.ok():
                executor.spin_once(timeout_sec=0.1)
            node.adapter.stop()
            executor.remove_node(node)
            node.destroy_node()
        executor.shutdown()
        rclpy.try_shutdown()


def main():
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    spin(FleetAdapter)


if __name__ == '__main__':
    main()
