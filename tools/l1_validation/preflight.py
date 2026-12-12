#!/usr/bin/env python3
"""Read-only robot1 TF/clock/odom sampling in the isolated PoC domain."""
import argparse
import json
import os
import time

from repair_rmf.tf_pose import attach


def sensor_blockers(sample):
    """Conservative observation gates using production TF time bounds."""
    from repair_rmf.tf_pose import FUTURE_TOL_SEC, MAX_AGE_SEC, WALL_TIMEOUT_SEC

    blockers = []
    progress_age = sample['clock_progress_wall_age']
    if sample['clock_publishers'] != 1 or progress_age is None or progress_age > WALL_TIMEOUT_SEC:
        blockers.append('clock_not_advancing_or_ambiguous')
    if sample['clock_resets']:
        blockers.append('clock_reset_during_observation')
    if not sample['localized']:
        blockers.append('not_localized')
    if sample['stale_reason']:
        blockers.append(sample['stale_reason'])
    wall_age, sim_age = sample['odom_wall_age'], sample['odom_sim_age']
    if (sample['odom_frames'] != ['odom', 'base_link']
            or wall_age is None or wall_age > WALL_TIMEOUT_SEC
            or sim_age is None or not -FUTURE_TOL_SEC <= sim_age <= MAX_AGE_SEC):
        blockers.append('odom_unavailable_or_stale')
    return list(dict.fromkeys(blockers))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--check-services', action='store_true')
    args = parser.parse_args()
    if not 0 < args.seconds <= 3600:
        parser.error('seconds must be within (0, 3600]')
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) not in (('141', 'LOCALHOST'), ('151', 'LOCALHOST')):
        parser.error('source scripts/env_poc.sh first')
    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.qos import qos_profile_sensor_data

    rclpy.init(args=[])
    node = rclpy.create_node('l1_robot1_observer')
    tf = attach(node, 'robot1')
    odom = None
    nav_checks = {}
    move_client = None
    if args.check_services:
        from lifecycle_msgs.srv import GetState
        from rclpy.action import ActionClient
        for name in ('map_server', 'amcl', 'controller_server', 'planner_server',
                     'bt_navigator', 'velocity_smoother', 'collision_monitor'):
            client = node.create_client(GetState, f'/robot1/{name}/get_state')
            nav_checks[name] = (client, None)
        try:
            from repair_interfaces.action import MoveTo
        except ImportError:
            pass
        else:
            move_client = ActionClient(node, MoveTo, '/robot1/move_to')

    def receive(msg):
        nonlocal odom
        stamp = msg.header.stamp
        odom = (time.monotonic(), stamp.sec + stamp.nanosec * 1e-9,
                msg.header.frame_id, msg.child_frame_id)

    node.create_subscription(Odometry, '/robot1/odometry/filtered', receive, qos_profile_sensor_data)
    previous_clock = None
    previous_reason = None
    last_progress = None
    clock_resets = 0
    next_sample = 0
    end = time.monotonic() + args.seconds
    try:
        while time.monotonic() < end and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.01)
            now = time.monotonic()
            if tf.clock != previous_clock:
                if previous_clock is not None and tf.clock < previous_clock:
                    clock_resets += 1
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
            sample = {
                'wall_monotonic': now, 'ros_time': tf.clock, 'tf_stamp': tf.stamp,
                'tf_age': None if tf.stamp is None or tf.clock is None else tf.clock - tf.stamp,
                'clock_publishers': node.count_publishers('/clock'), 'clock_resets': clock_resets,
                'clock_progress_wall_age': clock_age,
                'localized': tf.localized, 'pose': tf.get(), 'stale_reason': reason,
                'stale_transition': reason != previous_reason,
                'odom_wall_age': odom_wall_age, 'odom_sim_age': odom_sim_age,
                'odom_frames': None if odom is None else list(odom[2:]),
            }
            sample['sensor_blockers'] = sensor_blockers(sample)
            if args.check_services:
                lifecycle = {}
                for name, (client, future) in nav_checks.items():
                    if future is None and client.service_is_ready():
                        nav_checks[name] = client, client.call_async(GetState.Request())
                    lifecycle[name] = (future.result().current_state.label
                                       if future is not None and future.done() and not future.exception()
                                       else None)
                sample['nav2_lifecycle'] = lifecycle
                sample['move_to_available'] = None if move_client is None else move_client.server_is_ready()
                sample['unverified_gates'] = [
                    'localization_quality', 'fleet_online', 'observe_only',
                    'active_task_and_goal', 'waypoint_graph_alignment', 'ownership_and_reservations',
                ]
            print(json.dumps(sample, allow_nan=False), flush=True)
            previous_reason, next_sample = reason, now + 0.1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
