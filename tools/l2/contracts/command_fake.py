"""CPU-only consumer of the A02 l2_command v1 contract."""
import json
import math
import time
from threading import Lock

import rclpy
from repair_interfaces.action import MoveTo
from std_msgs.msg import String
from std_srvs.srv import SetBool

import timed_fake


class CommandFake(timed_fake.TimedFake):
    def __init__(self):
        super().__init__()
        self.robot = self.get_namespace().strip('/')
        self.commands = {}
        self.retired = set()
        self.used = set()
        self.command_lock = Lock()
        self.qa_deviated = False
        self.create_subscription(String, 'l2_command', self.receive_command, 10)
        self.create_service(SetBool, 'qa_deviate_itinerary', self.deviate)

    def deviate(self, request, response):
        self.qa_deviated = request.data
        if self.qa_deviated:
            self.y += 3.0
        response.success = True
        return response

    def receive_command(self, message):
        command = json.loads(message.data)
        if command['version'] != 1 or command['robot'] != self.robot:
            return
        token = command['goal_uuid']
        with self.command_lock:
            if command['kind'] == 'revoke':
                self.retired.add(token)
                self.commands.pop(token, None)
            elif command['kind'] == 'authorize' and token not in self.retired and token not in self.used:
                self.commands.setdefault(token, (command, time.monotonic() + 1.0))

    def _execute(self, goal):
        token = bytes(goal.goal_id.uuid).hex()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if goal.is_cancel_requested:
                return self.finish_cancel(goal, None)
            with self.command_lock:
                staged = self.commands.pop(token, None)
                if staged is not None:
                    self.used.add(token)
                    break
            time.sleep(0.02)
        else:
            with self.command_lock:
                self.retired.add(token)
            goal.abort()
            return MoveTo.Result()

        command, expires = staged
        now = self.get_clock().now().nanoseconds
        target = (goal.request.x, goal.request.y, goal.request.yaw)
        waypoints = command['waypoints']
        timings = [p['ros_ns'] for p in waypoints]
        if (time.monotonic() > expires
                or not command['issued_ros_ns'] - 200_000_000 <= now <= command['start_by_ros_ns']
                or command['map'] != 'L1' or target != tuple(command['target']) or not timings
                or any(a >= b for a, b in zip(timings, timings[1:]))
                or math.dist((self.x, self.y), waypoints[0]['pose'][:2]) > 0.13
                or math.dist(target[:2], waypoints[-1]['pose'][:2]) > 0.13):
            goal.abort()
            return MoveTo.Result()
        self.get_logger().info(f'BOUND booking={command["booking"]} uuid={token} '
                               f'plan={command["plan"]} set={command["set_revision"]}')
        previous = self.get_clock().now().nanoseconds
        clock_progress = time.monotonic()
        revoked_at = None
        while rclpy.ok():
            if goal.is_cancel_requested:
                return self.finish_cancel(goal, None)
            with self.command_lock:
                revoked = token in self.retired
            if revoked:
                revoked_at = revoked_at or time.monotonic()
                if time.monotonic() - revoked_at >= 1.0:
                    break
            elif not self.qa_deviated:
                now = self.get_clock().now().nanoseconds
                if now < previous or time.monotonic() - clock_progress > 2.0:
                    break
                if now > previous:
                    previous, clock_progress = now, time.monotonic()
                if now >= timings[-1]:
                    self.x, self.y, self.yaw = target
                    with self.command_lock:
                        self.retired.add(token)
                    goal.succeed()
                    return MoveTo.Result(success=True)
                for a, b in zip(waypoints, waypoints[1:]):
                    if a['ros_ns'] <= now < b['ros_ns']:
                        fraction = (now - a['ros_ns']) / (b['ros_ns'] - a['ros_ns'])
                        self.x, self.y = [u + fraction * (v - u) for u, v in zip(a['pose'][:2], b['pose'][:2])]
                        break
            time.sleep(0.02)
        goal.abort()
        return MoveTo.Result()


if __name__ == '__main__':
    timed_fake.TimedFake = CommandFake
    timed_fake.main()
