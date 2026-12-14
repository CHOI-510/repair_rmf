import time
from concurrent.futures import Future
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from action_msgs.msg import GoalStatus

from repair_rmf.adapter import RobotUnit
from repair_rmf.traffic import PendingMove, StrictTraffic


class TrafficTest(TestCase):
    def test_nonterminal_result_keeps_stopping_action(self):
        motion = SimpleNamespace(stopping=True, task_id='task', command=None)
        unit = SimpleNamespace(motion=motion, get_logger=Mock())
        result = Future()
        result.set_result(SimpleNamespace(
            status=GoalStatus.STATUS_UNKNOWN, result=SimpleNamespace(success=False)
        ))
        RobotUnit.on_result(unit, motion, result)
        self.assertIs(unit.motion, motion)

    def test_unconfirmed_stop_blocks_replacement_even_with_approval(self):
        move = PendingMove(None, Mock(okay=lambda: True), 'task', 7, float('inf'))
        handle = SimpleNamespace(current_task_id=lambda: 'task')
        unit = SimpleNamespace(
            pending=move, update_handle=SimpleNamespace(more=lambda: handle),
            participant=lambda: SimpleNamespace(current_plan_id=7),
            available=True, motion=None, stop_unconfirmed=True, goal_timeout=30.0,
            agreements=Mock(), plans=Mock(),
        )
        StrictTraffic.dispatch_pending(unit)
        self.assertIs(unit.pending, move)
        unit.agreements.approved_pair.assert_not_called()
        unit.plans.publish.assert_not_called()

    def test_stop_requires_fresh_post_terminal_stationary_pose_including_yaw(self):
        unit = SimpleNamespace(
            motion=object(), stop_unconfirmed=True, stopped_task='task', settle_after=None,
            stationary_pose=None, get_logger=Mock(), pose_timeout=1.0,
            get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=0)),
        )
        StrictTraffic.confirm_stop(unit)
        self.assertIsNone(unit.settle_after)
        unit.motion = None
        unit.pose_received = float('-inf')
        StrictTraffic.confirm_stop(unit)
        self.assertTrue(unit.stop_unconfirmed)
        unit.pose_received = unit.settle_after + 0.1
        unit.last_stamp_ns = 100_000_000
        unit.pose = (0.0, 0.0, 0.0)
        StrictTraffic.confirm_stop(unit)
        unit.last_stamp_ns += 250_000_000
        unit.pose = (0.0, 0.0, 0.2)
        StrictTraffic.confirm_stop(unit)
        self.assertTrue(unit.stop_unconfirmed)
        unit.last_stamp_ns += 250_000_000
        unit.pose_received += 0.25
        unit.tf = SimpleNamespace(moving=lambda: True, odom_advanced=unit.pose_received)
        StrictTraffic.confirm_stop(unit)
        self.assertTrue(unit.stop_unconfirmed)
        unit.tf.moving = lambda: False
        StrictTraffic.confirm_stop(unit)
        self.assertTrue(unit.stop_unconfirmed)
        unit.last_stamp_ns += 250_000_000
        unit.pose_received += 0.25
        StrictTraffic.confirm_stop(unit)
        self.assertFalse(unit.stop_unconfirmed)

    def test_stale_plan_callback_is_discarded(self):
        move = PendingMove(None, Mock(okay=lambda: True), 'task', 7, float('inf'))
        handle = SimpleNamespace(current_task_id=lambda: 'task')
        unit = SimpleNamespace(
            pending=move, update_handle=SimpleNamespace(more=lambda: handle),
            participant=lambda: SimpleNamespace(current_plan_id=8), get_logger=Mock(),
        )
        StrictTraffic.dispatch_pending(unit)
        self.assertIsNone(unit.pending)

    def test_expired_approved_motion_requests_rmf_replan_without_dispatch(self):
        destination = SimpleNamespace(map='shop', xy=(1.0, 0.0))
        move = PendingMove(destination, Mock(okay=lambda: True), 'task', 7, time.monotonic())
        handle = Mock(current_task_id=lambda: 'task')
        points = [SimpleNamespace(time=10, position=(0.0, 0.0, 0.0)),
                  SimpleNamespace(time=20, position=(1.0, 0.0, 0.0))]
        route = SimpleNamespace(map='shop', trajectory=SimpleNamespace(waypoints=points))
        plan = SimpleNamespace(plan=7, itinerary=[route])
        unit = SimpleNamespace(
            pending=move, update_handle=SimpleNamespace(more=lambda: handle),
            participant=lambda: SimpleNamespace(id=1, current_plan_id=7),
            available=True, motion=None, stop_unconfirmed=False, goal_timeout=30.0,
            agreements=Mock(), plans=Mock(), commands=Mock(), get_logger=Mock(),
            itineraries=SimpleNamespace(plans={1: plan}, set_versions={1: 2}),
            pose=(0.0, 0.0, 0.0),
            get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(nanoseconds=20)),
        )
        StrictTraffic.dispatch_pending(unit)
        self.assertIsNone(unit.pending)
        handle.replan.assert_called_once_with()
        unit.plans.publish.assert_not_called()
        unit.commands.publish.assert_not_called()
