"""Serialized experimental zone controller for an RMF fleet update handle."""


class ZoneLanes:
    def __init__(self, fleet_update, zones, lane_count, expected_robots):
        self.close = fleet_update.close_lanes
        self.open = fleet_update.open_lanes
        self.zones = {zone: frozenset(ids) for zone, ids in zones.items()}
        if any(not ids or any(type(i) is not int or not 0 <= i < lane_count for i in ids)
               for ids in self.zones.values()):
            raise ValueError('invalid zone lane index')
        self.expected_robots = frozenset(expected_robots)
        if not self.expected_robots:
            raise ValueError('expected robot inventory is required')
        self.locks = set()

    @property
    def closed(self):
        return frozenset().union(*(self.zones[zone] for zone, _ in self.locks))

    def acquire(self, zone, owner, clearance):
        """Require fresh pose, no occupancy, and no reservation for every robot.

        The caller provides one authoritative boolean clearance per robot under
        the same serialization as motion admission and equipment activation.
        Missing or uncertain clearance must be represented as false.
        """
        lanes = self.zones[zone]
        if not self.expected_robots.issubset(clearance) or any(
            clearance[robot] is not True for robot in self.expected_robots
        ):
            return False
        lock = (zone, owner)
        new_lanes = lanes - self.closed
        if new_lanes:
            self.close(sorted(new_lanes))
        self.locks.add(lock)
        return True

    def release(self, zone, owner):
        """Release only after the caller confirms the equipment has cleared."""
        lock = (zone, owner)
        if lock not in self.locks:
            return
        remaining = self.locks - {lock}
        others = frozenset().union(*(self.zones[key] for key, _ in remaining))
        reopening = self.zones[zone] - others
        if reopening:
            self.open(sorted(reopening))
        self.locks.remove(lock)

    def admits(self, route):
        """Missing route evidence blocks admission."""
        return route is not None and self.closed.isdisjoint(route)
