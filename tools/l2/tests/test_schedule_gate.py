from types import SimpleNamespace as NS
import unittest

from schedule_gate import NegotiatedPlans, minimum_separation, trajectory_segment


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

    def test_schedule_delta_replacement_and_version_gap(self):
        from schedule_gate import SchedulePlans

        plans = SchedulePlans()
        source = NS(participant=3, itinerary_version=4, plan=1,
                    itinerary=[NS(trajectory=NS(waypoints=[NS(time=100)]))])
        plans.apply(source)
        delay = NS(participant=3, itinerary_version=5, delay=20)
        self.assertEqual(plans.apply(delay).itinerary[0].trajectory.waypoints[0].time, 120)
        self.assertEqual(source.itinerary[0].trajectory.waypoints[0].time, 100)
        self.assertIsNone(plans.apply(delay))
        self.assertEqual(plans.apply(NS(participant=3, itinerary_version=7, delay=7)).itinerary, [])
        replacement = NS(participant=3, itinerary_version=8, plan=2, itinerary=source.itinerary)
        self.assertEqual(plans.apply(replacement).plan, 2)
        self.assertEqual(plans.apply(NS(participant=3, itinerary_version=9)).itinerary, [])

    def test_plan_comparison_holds_endpoint(self):
        from schedule_gate import initial_plan_separation

        def plan(robot, points):
            waypoints = [dict(time=t, position=[x, y, 0]) for t, x, y in points]
            return dict(type='ItinerarySet', data=dict(participant=robot, itinerary=[
                dict(map='L1', trajectory=dict(waypoints=waypoints))
            ]))

        self.assertEqual(initial_plan_separation([
            plan(1, [(0, 0, 0), (10, 0, 1)]),
            plan(2, [(20, -1, 1), (40, 1, 1)]),
        ]), 0)

    def test_negotiation_gate_ordering(self):
        gate = NegotiatedPlans()
        selected = NS(participant=1)
        gate.acknowledge(NS(conflict_version=2, acknowledgments=[
            NS(participant=1, updating=True, itinerary_version=5),
            NS(participant=2, updating=False, itinerary_version=5),
        ]))
        gate.conclusion(NS(conflict_version=2, resolved=True, table=[selected]))
        self.assertFalse(gate.approved(1, 5))
        gate.notice(NS(conflict_version=2, participants=[1, 2]))
        self.assertTrue(gate.approved(1, 5))
        self.assertFalse(gate.approved(1, 4))
        self.assertFalse(gate.approved(2, 5))
        gate.notice(NS(conflict_version=3, participants=[1, 2]))
        gate.notice(NS(conflict_version=2, participants=[1, 2]))
        gate.conclusion(NS(conflict_version=3, resolved=False, table=[selected]))
        self.assertFalse(gate.approved(1, 5))
