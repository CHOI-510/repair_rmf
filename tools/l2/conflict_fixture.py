"""Inject overlapping schedule routes without issuing any robot motion."""

from datetime import timedelta

import numpy as np
from rmf_adapter import schedule


def inject_conflict(adapter, robots):
    start = adapter.now() + timedelta(seconds=2)
    for robot, target in zip(robots, ((-12.5, -1.7), (-15.5, -1.7))):
        participant = robot.update_handle.more().unstable_get_participant()
        trajectory = schedule.Trajectory()
        points = [
            (0, (*robot.pose[:2], 0.0)),
            (5, (-14.0, -4.7, 0.0)),
            (10, (*target, 0.0)),
        ]
        for offset, position in points:
            trajectory.insert((start + timedelta(seconds=offset)).timestamp(),
                              np.array(position), np.zeros(3))
        participant.set_itinerary([schedule.Route('L1', trajectory)])


def replace_with_hold(adapter, robot):
    """Replace an active synthetic plan with a stationary Schedule proposal."""
    start = adapter.now().timestamp()
    position = np.array(robot.pose)
    trajectory = schedule.Trajectory()
    trajectory.insert(start, position, np.zeros(3))
    trajectory.insert(start + 5, position, np.zeros(3))
    participant = robot.update_handle.more().unstable_get_participant()
    participant.set_itinerary([schedule.Route('L1', trajectory)])
