#!/usr/bin/env python3
"""Read-only robot1 TF/clock/odom sampling in the isolated PoC domain."""
import argparse
import json
import os
import time

from repair_rmf.tf_pose import attach


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=15)
    args = parser.parse_args()
    if not 0 < args.seconds <= 3600:
        parser.error('seconds must be within (0, 3600]')
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('141', 'LOCALHOST'):
        parser.error('source scripts/env_poc.sh first')
    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.qos import qos_profile_sensor_data

    rclpy.init(args=[])
    node = rclpy.create_node('l1_robot1_observer')
    tf = attach(node, 'robot1')
    odom = None

    def receive(msg):
        nonlocal odom
        stamp = msg.header.stamp
        odom = (time.monotonic(), stamp.sec + stamp.nanosec * 1e-9,
                msg.header.frame_id, msg.child_frame_id)

    node.create_subscription(Odometry, '/robot1/odometry/filtered', receive, qos_profile_sensor_data)
    previous_clock = None
    previous_reason = None
    last_progress = None
    next_sample = 0
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.01)
            now = time.monotonic()
            if tf.clock != previous_clock:
                if previous_clock is not None and tf.clock < previous_clock:
                    odom = None
                    last_progress = None
                elif previous_clock is not None:
                    last_progress = now
                previous_clock = tf.clock
            reason = tf.stale_reason()
            if reason == previous_reason and now < next_sample:
                continue
            clock_age = None if last_progress is None else now - last_progress
            odom_wall_age = None if odom is None else now - odom[0]
            odom_sim_age = None if odom is None or tf.clock is None else tf.clock - odom[1]
            print(json.dumps({
                'wall_monotonic': now, 'ros_time': tf.clock, 'tf_stamp': tf.stamp,
                'tf_age': None if tf.stamp is None else tf.clock - tf.stamp if tf.clock is not None else None,
                'clock_publishers': node.count_publishers('/clock'),
                'clock_progress_wall_age': clock_age,
                'localized': tf.localized, 'pose': tf.get(), 'stale_reason': reason,
                'stale_transition': reason != previous_reason,
                'odom_wall_age': odom_wall_age, 'odom_sim_age': odom_sim_age,
                'odom_frames': None if odom is None else odom[2:],
            }), flush=True)
            previous_reason, next_sample = reason, now + 0.1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
