import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from repair_rmf.adapter import FakeFleet


class PoseStatusTest(unittest.TestCase):
    def test_stale_pose_overrides_status_once_and_recovery_clears_it(self):
        handle = Mock()
        node = SimpleNamespace(
            reported_offline=False, get_logger=Mock(),
            update_handle=SimpleNamespace(more=lambda: handle),
        )
        for fresh in (True, False, False, True, True):
            FakeFleet.sync_pose_status(node, fresh)
        self.assertEqual(
            [c.args[0] for c in handle.override_status.call_args_list], ['offline', None])


if __name__ == '__main__':
    unittest.main()
