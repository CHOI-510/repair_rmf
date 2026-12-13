"""Synthetic MoveTo server that plays an EFC segment on the RMF time axis."""
import math
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
from nav_msgs.msg import Odometry
from rclpy.executors import MultiThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.action import MoveTo
from repair_navigation.fake_move_to_server import FakeMoveTo
from rmf_traffic_msgs.msg import ItinerarySet
from tf2_msgs.msg import TFMessage

from repair_rmf.schedule_gate import trajectory_segment


class TimedFake(FakeMoveTo):
    def __init__(self):
        super().__init__()
        start = self.declare_parameter('initial_pose', [math.nan, math.nan, math.nan]).value
        if all(math.isfinite(value) for value in start):
            self.x, self.y, self.yaw = start
        self.require_new_plan_on_cancel = self.declare_parameter('require_new_plan_on_cancel', False).value
        self.canceled_plan = None
        self.cancel_delay = self.declare_parameter('cancel_terminal_delay', 0.0).value
        self.plan = None
        self.create_subscription(ItinerarySet, 'l2_itinerary', self.receive_plan, 10)
        self.tf_pose = self.declare_parameter('publish_tf_pose', False).value
        if self.tf_pose:
            self.destroy_publisher(self.pub)
            self.tf_pub = self.create_publisher(TFMessage, 'tf', 10)
            self.odom_pub = self.create_publisher(Odometry, 'odometry/filtered', 10)
            latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
            self.localization_pub = self.create_publisher(PoseWithCovarianceStamped, 'amcl_pose', latched)
            self.previous_measurement = None

    def _publish(self):
        if not self.tf_pose:
            super()._publish()
            return
        now = self.get_clock().now()
        transform = TransformStamped()
        transform.header.stamp, transform.header.frame_id = now.to_msg(), 'map'
        transform.child_frame_id = 'base_link'
        x, y, yaw = self.x, self.y, self.yaw
        transform.transform.translation.x, transform.transform.translation.y = x, y
        transform.transform.rotation.z = math.sin(yaw / 2.0)
        transform.transform.rotation.w = math.cos(yaw / 2.0)
        self.tf_pub.publish(TFMessage(transforms=[transform]))
        odom = Odometry(header=transform.header, child_frame_id='base_link')
        if self.previous_measurement is None:
            self.localization_pub.publish(PoseWithCovarianceStamped(header=transform.header))
        else:
            stamp, previous_x, previous_y, previous_yaw = self.previous_measurement
            elapsed = (now.nanoseconds - stamp) / 1e9
            if elapsed > 0:
                odom.twist.twist.linear.x = math.hypot(x - previous_x, y - previous_y) / elapsed
                odom.twist.twist.angular.z = math.remainder(yaw - previous_yaw, math.tau) / elapsed
        self.previous_measurement = now.nanoseconds, x, y, yaw
        self.odom_pub.publish(odom)

    def receive_plan(self, message):
        if self.plan is None or message.itinerary_version >= self.plan.itinerary_version:
            self.plan = message

    def finish_cancel(self, goal, plan):
        if self.require_new_plan_on_cancel and plan is not None:
            self.canceled_plan = plan.plan
        if self.cancel_delay:
            self.get_logger().info('QA_CANCEL_TERMINAL_HELD')
            time.sleep(self.cancel_delay)
        goal.canceled()
        return MoveTo.Result()

    def _execute(self, goal):
        target = goal.request
        start = (self.x, self.y)
        end = (target.x, target.y)
        if math.dist(start, end) <= 0.13:
            if goal.is_cancel_requested:
                return self.finish_cancel(goal, None)
            self.x, self.y, self.yaw = target.x, target.y, target.yaw
            goal.succeed()
            return MoveTo.Result(success=True)
        timeout = time.monotonic() + 2.0
        segment = None
        plan = None
        while rclpy.ok() and time.monotonic() < timeout:
            if goal.is_cancel_requested:
                return self.finish_cancel(goal, plan)
            plan = self.plan
            if plan is not None and plan.plan != self.canceled_plan:
                segment = trajectory_segment(plan, 'L1', start, end)
                if segment:
                    break
            time.sleep(0.02)
        if not segment:
            goal.abort()
            return MoveTo.Result()
        cursor = segment[0].time
        previous = self.get_clock().now().nanoseconds
        version = plan.itinerary_version
        underway = False
        while rclpy.ok():
            if goal.is_cancel_requested:
                return self.finish_cancel(goal, plan)
            latest = self.plan
            if latest.plan != plan.plan or not latest.itinerary:
                # Freeze at the measured pose. A new EFC command must authorize motion.
                self.get_logger().warning(f'TIMED_INVALIDATED plan={plan.plan} new_plan={latest.plan}')
                goal.abort()
                return MoveTo.Result()
            now = self.get_clock().now().nanoseconds
            # EFC publishes active ETA feedback on the same delay stream. Use
            # shifts to schedule departure and retain active timing as evidence,
            # without commanding the robot to follow its own ETA feedback.
            updated = trajectory_segment(latest, 'L1', start, end)
            if not updated:
                goal.abort()
                return MoveTo.Result()
            shift = updated[0].time - segment[0].time
            if latest.itinerary_version != version:
                self.get_logger().info(f'TIMED_UPDATE plan={plan.plan} version={latest.itinerary_version} shift_ns={shift}')
                version = latest.itinerary_version
            if underway or now >= segment[0].time + shift:
                underway = True
                cursor += max(0, now - previous)
            previous = now
            if cursor >= segment[-1].time:
                break
            for a, b in zip(segment, segment[1:]):
                if cursor < b.time:
                    fraction = (cursor - a.time) / (b.time - a.time)
                    self.x, self.y = [u + fraction * (v - u)
                                      for u, v in zip(a.position[:2], b.position[:2])]
                    break
            time.sleep(0.02)
        if not rclpy.ok():
            return MoveTo.Result()
        self.x, self.y, self.yaw = target.x, target.y, target.yaw
        self.get_logger().info(
            f'TIMED_ARRIVAL plan={plan.plan} scheduled_ns={updated[-1].time} '
            f'actual_ns={self.get_clock().now().nanoseconds}'
        )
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
