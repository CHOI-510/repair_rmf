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


def inject_against_active(idle, active):
    """Publish opposite transit over the active robot's central-lane time window."""
    participant = active.update_handle.more().unstable_get_participant()
    routes = participant.get_itinerary()
    if not routes or routes[0].trajectory.size() < 2:
        return False
    source = routes[0].trajectory
    central = [i for i in range(source.size()) if abs(source.position(i)[1] + 4.7) < 0.01]
    arrivals = [i for i in central if abs(source.position(i)[0] + 15.5) < 0.01]
    departures = [i for i in central if abs(source.position(i)[0] + 12.5) < 0.01]
    if not arrivals or not departures or max(departures) >= min(arrivals):
        return False
    begin, end = source.time(max(departures)), source.time(min(arrivals))
    trajectory = schedule.Trajectory()
    for fraction in (0.0, 0.5, 1.0):
        trajectory.insert(begin + (end - begin) * fraction,
                          np.array([-15.5 + 3 * fraction, -4.7, 0.0]),
                          np.array([3 / (end - begin), 0.0, 0.0]))
    idle.update_handle.more().unstable_get_participant().set_itinerary(
        [schedule.Route('L1', trajectory)]
    )
    return True


def inject_moving_conflict(adapter, robots):
    """Create a prospective head-on Schedule conflict, without commanding movement."""
    start = adapter.now().timestamp() + 2.0
    for robot, direction in zip(robots, (1, -1)):
        participant = robot.update_handle.more().unstable_get_participant()
        trajectory = schedule.Trajectory()
        for offset, x in ((0, -3.0 * direction), (5, 0.0), (10, 3.0 * direction)):
            trajectory.insert(start + offset, np.array([x, 0.0, 0.0]), np.zeros(3))
        participant.set_itinerary([schedule.Route('L1', trajectory)])
        robot.get_logger().info(
            f'INJECT_MOVING_CONFLICT plan={participant.current_plan_id} pose={robot.pose}'
        )
