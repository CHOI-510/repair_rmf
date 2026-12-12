from types import SimpleNamespace as NS
import unittest

from schedule_gate import minimum_separation, trajectory_segment


class ScheduleTests(unittest.TestCase):
    def test_wait_is_kept_at_departure(self):
        points = [NS(position=(x, 0, 0), time=t) for t, x in enumerate([0, 0, 1, 2])]
        plan = NS(itinerary=[NS(map='L1', trajectory=NS(waypoints=points))])
        self.assertEqual(trajectory_segment(plan, 'L1', (0, 0), (2, 0)), points[1:])
        self.assertIsNone(trajectory_segment(plan, 'L1', (2, 0), (0, 0)))
        self.assertIsNone(trajectory_segment(plan, 'L2', (0, 0), (2, 0)))

    def test_alignment_and_gap(self):
        self.assertEqual(minimum_separation([(10, 1, 0)], [(0, 0, 0), (20, 2, 0)]), 0)
        self.assertIsNone(minimum_separation([(10, 1, 0)], [(0, 0, 0), (20, 2, 0)], 15))
