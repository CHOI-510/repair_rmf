"""Read-only planned departure lookup for the synthetic EFC fixture."""


def trajectory_segment(itinerary, level, start, target, tolerance=0.13):
    """Find a forward segment by endpoint, retaining the planned wait at start."""
    from math import dist

    for route in itinerary.itinerary:
        if route.map != level:
            continue
        leaving = None
        points = route.trajectory.waypoints
        for index, waypoint in enumerate(points):
            xy = waypoint.position[:2]
            if dist(xy, start) <= tolerance:
                leaving = index
            elif leaving is not None and dist(xy, target) <= tolerance:
                return points[leaving:index + 1]
    return None


def minimum_separation(first, second, max_gap_ns=200_000_000):
    """Compare stamped poses by interpolating robot2 at robot1's sample times."""
    from bisect import bisect_left
    from math import dist

    second = sorted(second)
    times = [sample[0] for sample in second]
    minimum = None
    for stamp, x, y in first:
        index = bisect_left(times, stamp)
        if index < len(times) and times[index] == stamp:
            position = second[index][1:]
        elif 0 < index < len(times) and times[index] - times[index - 1] <= max_gap_ns:
            a, b = second[index - 1], second[index]
            ratio = (stamp - a[0]) / (b[0] - a[0])
            position = [start + (end - start) * ratio for start, end in zip(a[1:], b[1:])]
        else:
            continue
        separation = dist((x, y), position)
        minimum = separation if minimum is None else min(minimum, separation)
    return minimum
