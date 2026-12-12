"""Synthetic MoveTo server that plays an EFC segment on the RMF time axis."""
import math
import time

import rclpy
from rclpy.executors import MultiThreadedExecutor
from repair_interfaces.action import MoveTo
from repair_navigation.fake_move_to_server import FakeMoveTo
from rmf_traffic_msgs.msg import ItinerarySet

from schedule_gate import trajectory_segment


class TimedFake(FakeMoveTo):
    def __init__(self):
        super().__init__()
        self.plan = None
        self.create_subscription(ItinerarySet, 'l2_itinerary', self.receive_plan, 10)

    def receive_plan(self, message):
        self.plan = message

    def _execute(self, goal):
        target = goal.request
        start = (self.x, self.y)
        end = (target.x, target.y)
        if math.dist(start, end) <= 0.13:
            return super()._execute(goal)
        timeout = time.monotonic() + 2.0
        segment = None
        while rclpy.ok() and time.monotonic() < timeout:
            if goal.is_cancel_requested:
                goal.canceled()
                return MoveTo.Result()
            if self.plan is not None:
                segment = trajectory_segment(self.plan, 'L1', start, end)
                if segment:
                    break
            time.sleep(0.02)
        if not segment:
            goal.abort()
            return MoveTo.Result()
        for a, b in zip(segment, segment[1:]):
            while rclpy.ok():
                if goal.is_cancel_requested:
                    goal.canceled()
                    return MoveTo.Result()
                now = self.get_clock().now().nanoseconds
                if now >= b.time:
                    break
                fraction = max(0.0, (now - a.time) / (b.time - a.time))
                self.x, self.y = [u + fraction * (v - u)
                                  for u, v in zip(a.position[:2], b.position[:2])]
                time.sleep(0.02)
        if not rclpy.ok():
            goal.abort()
            return MoveTo.Result()
        self.x, self.y, self.yaw = target.x, target.y, target.yaw
        goal.succeed()
        return MoveTo.Result(success=True)


def main():
    rclpy.init()
    node = TimedFake()
    executor = MultiThreadedExecutor(num_threads=4)
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
