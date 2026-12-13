"""Inject overlapping schedule routes without issuing any robot motion."""

from datetime import timedelta

import numpy as np
from rmf_adapter import schedule


def inject_conflict(adapter, robots, label):
    """Create a prospective head-on Schedule conflict, without commanding movement."""
    start = adapter.now().timestamp() + 2.0
    for robot, direction in zip(robots, (1, -1)):
        participant = robot.update_handle.more().unstable_get_participant()
        trajectory = schedule.Trajectory()
        for offset, x in ((0, -3.0 * direction), (5, 0.0), (10, 3.0 * direction)):
            trajectory.insert(start + offset, np.array([x, 0.0, 0.0]), np.zeros(3))
        participant.set_itinerary([schedule.Route('L1', trajectory)])
        robot.get_logger().info(
            f'{label} plan={participant.current_plan_id} pose={robot.pose}'
        )
