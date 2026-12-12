import unittest
from unittest.mock import Mock

from lanes import ZoneLanes


class ZoneTests(unittest.TestCase):
    def setUp(self):
        self.fleet = Mock()
        self.lanes = ZoneLanes(self.fleet, {'crossing': [4, 5], 'overlap': [5, 6]},
                               16, ['robot1', 'robot2'])
        self.clearance = {'robot1': True, 'robot2': True}

    def test_overlap_and_duplicate_events(self):
        self.assertTrue(self.lanes.acquire('crossing', 'equipment', self.clearance))
        self.assertTrue(self.lanes.acquire('crossing', 'equipment', self.clearance))
        self.fleet.close_lanes.assert_called_once_with([4, 5])
        self.assertTrue(self.lanes.acquire('overlap', 'other', self.clearance))
        self.fleet.close_lanes.assert_called_with([6])
        self.assertFalse(self.lanes.admits([2, 5]))
        self.assertTrue(self.lanes.admits([8, 10, 12]))
        self.lanes.release('crossing', 'equipment')
        self.lanes.release('crossing', 'equipment')
        self.fleet.open_lanes.assert_called_once_with([4])
        self.assertFalse(self.lanes.admits([5]))
        self.lanes.release('overlap', 'other')
        self.fleet.open_lanes.assert_called_with([5, 6])
        self.assertTrue(self.lanes.admits([4, 5, 6]))

    def test_unknown_and_inflight_block_approval(self):
        for clearance in ({'robot1': True}, {'robot1': True, 'robot2': False},
                          {'robot1': True, 'robot2': None}):
            self.assertFalse(self.lanes.acquire('crossing', 'equipment', clearance))
        self.fleet.close_lanes.assert_not_called()
        self.assertFalse(self.lanes.admits(None))

    def test_close_failure_does_not_approve(self):
        self.fleet.close_lanes.side_effect = RuntimeError('unavailable')
        with self.assertRaises(RuntimeError):
            self.lanes.acquire('crossing', 'equipment', self.clearance)
        self.assertEqual(self.lanes.closed, frozenset())
