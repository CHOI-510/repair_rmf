import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock

from repair_rmf.adapter import FakeFleet, Motion


def execution(identity):
    return SimpleNamespace(
        identifier=SimpleNamespace(is_same=lambda other: other is identity),
        okay=lambda: True,
    )


class MotionGuardTest(unittest.TestCase):
    def test_repeated_activity_keeps_original_motion(self):
        identity = object()
        original = Motion(execution(identity), 'task1', (1, 2, 0), 55)
        node = SimpleNamespace(
            motion=original,
            update_handle=SimpleNamespace(
                more=lambda: SimpleNamespace(current_task_id=lambda: 'task1')
            ),
            fail=Mock(),
            cancel_task=Mock(),
        )
        duplicate = SimpleNamespace(identifier=identity, okay=lambda: True)
        FakeFleet.navigate(node, None, duplicate)
        self.assertIs(node.motion, original)
        node.fail.assert_not_called()
        node.cancel_task.assert_not_called()

    def test_late_accept_is_canceled_and_cannot_displace_new_owner(self):
        previous = Motion(execution(object()), 'old_task', (1, 2, 0), 55, stopping=True)
        current = Motion(execution(object()), 'new_task', (3, 4, 0), 60)
        result = Future()
        handle = SimpleNamespace(
            accepted=True, goal_id=SimpleNamespace(uuid=range(16)),
            get_result_async=lambda: result,
        )
        accepted = Future()
        accepted.set_result(handle)
        node = SimpleNamespace(
            motion=current, on_result=Mock(), request_action_cancel=Mock(),
            get_logger=Mock(),
        )
        FakeFleet.on_goal(node, previous, accepted)
        node.request_action_cancel.assert_called_once_with(previous)
        self.assertIs(node.motion, current)

    def test_late_result_is_ignored_before_decoding(self):
        previous = Motion(execution(object()), 'old_task', (1, 2, 0), 55)
        current = Motion(execution(object()), 'new_task', (3, 4, 0), 60)
        node = SimpleNamespace(motion=current)
        response = Mock()
        FakeFleet.on_result(node, previous, response)
        response.result.assert_not_called()
        self.assertIs(node.motion, current)

    def test_stop_before_action_acceptance_retains_slot(self):
        command = Motion(execution(object()), 'task', (1, 2, 0), 55)
        node = SimpleNamespace(
            motion=command, set_available=Mock(), request_action_cancel=Mock(),
            get_logger=Mock(),
        )
        FakeFleet.stop_motion(node, command, 'timeout')
        self.assertTrue(command.stopping)
        self.assertIs(node.motion, command)
        node.request_action_cancel.assert_not_called()
        node.set_available.assert_called_once_with(False)


if __name__ == '__main__':
    unittest.main()
