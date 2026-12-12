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


class SchedulePlans:
    """Materialize versioned RMF itinerary mutations without altering source messages."""

    def __init__(self):
        self.plans = {}
        self.versions = {}
        self.set_versions = {}

    def apply(self, message):
        from copy import deepcopy

        participant = message.participant
        previous = self.versions.get(participant, -1)
        version = message.itinerary_version
        if version <= previous:
            return None
        self.versions[participant] = version
        if hasattr(message, 'itinerary'):
            self.plans[participant] = message
            self.set_versions[participant] = version
            return message
        plan = self.plans.get(participant)
        if plan is None:
            return None
        plan = deepcopy(plan)
        plan.itinerary_version = version
        if not hasattr(message, 'delay') or version != previous + 1:
            # A clear or missing delta invalidates replay until another full set.
            plan.itinerary = []
        else:
            for route in plan.itinerary:
                for waypoint in route.trajectory.waypoints:
                    waypoint.time += message.delay
        self.plans[participant] = plan
        return plan


class NegotiatedPlans:
    """Authorize a Set revision using the latest conflict for its participant."""

    def __init__(self):
        self.latest = {}
        self.participants = {}
        self.selected = {}
        self.acks = {}

    def notice(self, message):
        self.participants[message.conflict_version] = set(message.participants)
        for participant in message.participants:
            self.latest[participant] = max(message.conflict_version,
                                           self.latest.get(participant, -1))

    def conclusion(self, message):
        self.selected[message.conflict_version] = {
            entry.participant for entry in message.table
        } if message.resolved else set()

    def acknowledge(self, message):
        for ack in message.acknowledgments:
            self.acknowledge_entry(message.conflict_version, ack)

    def acknowledge_entry(self, conflict, ack):
        self.acks[conflict, ack.participant] = ack.itinerary_version if ack.updating else None

    def approved(self, participant, set_version):
        conflict = self.latest.get(participant)
        return (set_version is not None
                and participant in self.selected.get(conflict, ())
                and self.acks.get((conflict, participant)) == set_version)


    def approved_pair(self, participant, set_versions):
        conflict = self.latest.get(participant)
        pair = self.participants.get(conflict, ())
        return len(pair) == 2 and all(
            self.latest.get(peer) == conflict and self.approved(peer, set_versions.get(peer))
            for peer in pair
        )


def point_segment_distance(point, start, end):
    from math import dist

    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if not length_squared:
        return dist(point, start)
    along = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    at = min(1.0, max(0.0, along))
    return dist(point, (start[0] + at * dx, start[1] + at * dy))


def initial_plan_separation(updates):
    """Minimum over the first L1 plans, holding start/end poses at the horizon."""
    from bisect import bisect_right

    plans = {}
    for update in updates:
        if update['type'] != 'ItinerarySet':
            continue
        data = update['data']
        for route in data['itinerary']:
            if route['map'] != 'L1':
                continue
            points = route['trajectory']['waypoints']
            if len(points) >= 2:
                plans.setdefault(data['participant'], points)
    if len(plans) != 2:
        return None
    first, second = plans.values()
    stamps = sorted({point['time'] for points in (first, second) for point in points})

    def position(points, stamp):
        index = bisect_right([point['time'] for point in points], stamp)
        if index == 0 or index == len(points):
            return points[0 if index == 0 else -1]['position'][:2]
        a, b = points[index - 1:index + 1]
        t = (stamp - a['time']) / (b['time'] - a['time'])
        return [x + (y - x) * t for x, y in zip(a['position'][:2], b['position'][:2])]

    relative = [[a - b for a, b in zip(position(first, t), position(second, t))]
                for t in stamps]
    return min(point_segment_distance((0, 0), a, b)
               for a, b in zip(relative, relative[1:]))
