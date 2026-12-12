import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from repair_rmf.adapter import FakeFleet, tf_detail
from repair_rmf.tf_pose import TfPose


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

    def test_tf_detail_reports_values_without_changing_the_verdict(self):
        wall = [100.0]
        state = TfPose(wall=lambda: wall[0])
        self.assertIn('tf_stamp=none sim_now=none age=none', tf_detail(state))
        state.on_clock(10.0)
        state.on_localization('map')
        state.update(9.0, 0.0, 0.0, 0.0)
        wall[0] = 100.25
        self.assertEqual(
            tf_detail(state),
            'tf_stamp=9.000 sim_now=10.000 age=1.000 wall_since_clock=0.250 wall_since_tf=0.250 '
            'odom_stamp=none wall_since_odom=none')
        self.assertEqual(state.stale_reason(), 'tf_stale')


if __name__ == '__main__':
    unittest.main()
