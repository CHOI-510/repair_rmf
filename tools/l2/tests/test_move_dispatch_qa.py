"""Exercise rejected callbacks at the L2 adapter boundary with recorded calls."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock

from adapter import Robot
from schedule_gate import NegotiatedPlans, SchedulePlans


class MoveDispatchQA(TestCase):
    def test_duplicate_callback_after_dispatch_never_queues(self):
        identifier = Mock()
        identifier.is_same.return_value = True
        execution = NS(identifier=identifier, okay=lambda: True)
        robot = NS(last_dispatched=identifier, get_logger=Mock(), pending=None,
                   dispatch_navigation=Mock())
        Robot.navigate(robot, NS(graph_index=2, xy=(0, 0)), execution)
        self.assertIsNone(robot.pending)
        robot.dispatch_navigation.assert_not_called()

    def test_old_callback_plan_never_sends_move(self):
        robot = NS(pending=(None, NS(okay=lambda: True), 'task', 0, False),
                   pose=(0, 0, 0), pending_plan_id=10, agreements=object(), itineraries=SchedulePlans(),
                   update_handle=NS(more=lambda: NS(current_task_id=lambda: 'task',
                                                   unstable_get_participant=lambda: NS(id=1, current_plan_id=11))),
                   get_logger=Mock(), action=Mock(), plans=Mock())
        Robot.dispatch_pending(robot)
        self.assertIsNone(robot.pending)
        robot.action.send_goal_async.assert_not_called()
        robot.plans.publish.assert_not_called()

    def test_replacement_waits_while_old_action_slot_is_owned(self):
        robot = NS(replacement=(None, NS(okay=lambda: True), 'task', float('inf'), 11),
                   replacement_pose=(1, (0, 0)), goal_timeout=30.0,
                   motion=object(), available=True,
                   update_handle=NS(more=lambda: NS(current_task_id=lambda: 'task')),
                   dispatch_navigation=Mock())
        Robot.dispatch_replacement(robot)
        self.assertIsNotNone(robot.replacement)
        self.assertIsNone(robot.replacement_pose)
        robot.dispatch_navigation.assert_not_called()

    def test_new_unresolved_notice_stops_an_active_action(self):
        motion = NS(stopping=False)
        robot = NS(motion=motion, agreements=NegotiatedPlans(), itineraries=SchedulePlans(),
                   update_handle=NS(more=lambda: NS(unstable_get_participant=lambda: NS(id=1))),
                   stop_motion=Mock())
        Robot.on_negotiation_notice(robot, NS(conflict_version=2, participants=[1, 2]))
        robot.stop_motion.assert_called_once_with(motion, 'rmf_replacement')
        self.assertFalse(robot.agreements.approved_pair(1, {1: 8, 2: 9}))
