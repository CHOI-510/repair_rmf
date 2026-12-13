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

    def test_stale_tf_blocks_enrollment_and_logs_diagnostics(self):
        tf = TfPose(wall=lambda: 100.0)
        unit = SimpleNamespace(
            name='robot1', tf=tf, stale_reason='', pose=None, pose_received=42.0, pose_timeout=1.0,
            shutting_down=False, update_handle=None, get_logger=Mock(), node=SimpleNamespace(sim_time=True),
        )
        FakeFleet.tick(unit)
        self.assertEqual(unit.pose_received, float('-inf'))
        self.assertTrue(unit.stale_reason)
        unit.get_logger.return_value.info.assert_called_once()

    def test_sim_time_rewind_quarantines_a_relocalized_unit(self):
        tf = TfPose(wall=lambda: 100.0, require_odom=True)
        tf.on_clock(10.0)
        tf.on_clock(2.0)
        tf.on_localization('map')
        tf.update(2.0, 1.0, 2.0, 0.0)
        tf.on_odom(2.0, 0.0, 0.0)
        self.assertIsNotNone(tf.get())
        unit = SimpleNamespace(
            name='robot1', tf=tf, stale_reason='', pose=None, pose_received=42.0, pose_timeout=1.0,
            shutting_down=False, update_handle=None, get_logger=Mock(), node=SimpleNamespace(sim_time=True),
        )
        FakeFleet.tick(unit)
        self.assertEqual(unit.stale_reason, 'clock_reset')
        self.assertEqual(unit.pose_received, float('-inf'))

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
            'tf_stamp=9.000 sim_now=10.000 age=1.000 wall_since_clock=0.250 wall_since_tf=0.250')
        self.assertEqual(state.stale_reason(), 'tf_stale')


if __name__ == '__main__':
    unittest.main()
