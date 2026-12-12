#!/usr/bin/env python3
"""Read-only robot1 TF/clock/odom sampling in the isolated PoC domain."""
import argparse
from collections import Counter
import json
import math
import os
import time
from pathlib import Path

from repair_rmf.l1_preflight import LIFECYCLE, check_waypoints, preflight_result
from repair_rmf.tf_pose import (FUTURE_TOL_SEC, MAX_AGE_SEC, STILL_ANGULAR, STILL_LINEAR,
                                WALL_TIMEOUT_SEC, attach)


def sensor_blockers(sample):
    """Conservative observation gates using production TF time bounds."""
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
    elif sample['pose'] is None:
        blockers.append('tf_pose_invalid')
    wall_age, sim_age = sample['odom_wall_age'], sample['odom_sim_age']
    if (sample['odom_frames'] != ['odom', 'base_link']
            or wall_age is None or wall_age > WALL_TIMEOUT_SEC
            or sim_age is None or not -FUTURE_TOL_SEC <= sim_age <= MAX_AGE_SEC):
        blockers.append('odom_unavailable_or_stale')
    return list(dict.fromkeys(blockers))


def observe(seconds, check_services):
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped
    from nav_msgs.msg import Odometry
    from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
    from tf2_msgs.msg import TFMessage

    rclpy.init(args=[])
    node = rclpy.create_node('l1_robot1_observer')
    tf = attach(node, 'robot1')
    odom = None
    amcl = None
    edges = {('map', 'odom'): None, ('odom', 'base_link'): None}
    nav_checks = {}
    lifecycle = {}
    move_client = None
    move_to_error = None
    if check_services:
        from lifecycle_msgs.srv import GetState
        from rclpy.action import ActionClient
        for name in LIFECYCLE:
            client = node.create_client(GetState, f'/robot1/{name}/get_state')
            nav_checks[name] = (client, None)
        try:
            from repair_interfaces.action import MoveTo
        except ImportError as error:
            move_to_error = str(error)
        else:
            move_client = ActionClient(node, MoveTo, '/robot1/move_to')

    def receive(msg):
        nonlocal odom
        stamp = msg.header.stamp
        stamp_seconds = stamp.sec + stamp.nanosec * 1e-9
        if odom is not None and stamp_seconds <= odom[1]:
            return
        odom = (time.monotonic(), stamp_seconds,
                msg.header.frame_id, msg.child_frame_id,
                math.hypot(msg.twist.twist.linear.x, msg.twist.twist.linear.y),
                abs(msg.twist.twist.angular.z))

    def receive_tf(msg):
        for transform in msg.transforms:
            edge = transform.header.frame_id, transform.child_frame_id
            if edge in edges:
                stamp = transform.header.stamp
                stamp_seconds = stamp.sec + stamp.nanosec * 1e-9
                if edges[edge] is None or stamp_seconds > edges[edge][0]:
                    edges[edge] = (stamp_seconds, time.monotonic())

    def receive_amcl(msg):
        nonlocal amcl
        stamp = msg.header.stamp
        position, rotation = msg.pose.pose.position, msg.pose.pose.orientation
        pose_values = (position.x, position.y, position.z, rotation.x, rotation.y, rotation.z, rotation.w)
        amcl = {
            'pose_valid': all(map(math.isfinite, pose_values)) and any(pose_values[3:]),
            'frame': msg.header.frame_id,
            'stamp': stamp.sec + stamp.nanosec * 1e-9,
            'covariance_xy_yaw': [
                value if math.isfinite(value) else None
                for value in (msg.pose.covariance[0], msg.pose.covariance[7], msg.pose.covariance[35])
            ],
        }

    node.create_subscription(TFMessage, '/robot1/tf', receive_tf, 100)
    latched = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    node.create_subscription(PoseWithCovarianceStamped, '/robot1/amcl_pose', receive_amcl, latched)

    node.create_subscription(Odometry, '/robot1/odometry/filtered', receive, qos_profile_sensor_data)
    previous_clock = None
    previous_reason = None
    last_progress = None
    clock_resets = 0
    next_sample = 0
    end = time.monotonic() + seconds
    try:
        while time.monotonic() < end and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.01)
            now = time.monotonic()
            if tf.clock != previous_clock:
                if previous_clock is not None and tf.clock < previous_clock:
                    clock_resets += 1
                    odom = None
                    amcl = None
                    for edge in edges:
                        edges[edge] = None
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
            pose = tf.get()
            if pose is not None and not all(map(math.isfinite, pose)):
                pose = None
            sample = {
                'wall_monotonic': now, 'ros_time': tf.clock, 'tf_stamp': tf.stamp,
                'tf_age': None if tf.stamp is None or tf.clock is None else tf.clock - tf.stamp,
                'clock_publishers': node.count_publishers('/clock'), 'clock_resets': clock_resets,
                'clock_progress_wall_age': clock_age,
                'localized': tf.localized, 'pose': pose, 'stale_reason': reason,
                'stale_transition': reason != previous_reason,
                'odom_wall_age': odom_wall_age, 'odom_sim_age': odom_sim_age,
                'odom_frames': None if odom is None else list(odom[2:4]),
                'odom_speed_xy_yaw': None if odom is None else [
                    speed if math.isfinite(speed) else None for speed in odom[4:]
                ],
                'amcl': amcl,
                'tf_edges': {
                    '->'.join(edge): {
                        'stamp': data[0] if data else None,
                        'age': tf.clock - data[0] if data and tf.clock is not None else None,
                        'wall_age': now - data[1] if data else None,
                    }
                    for edge, data in edges.items()
                },
            }
            sample['sensor_blockers'] = sensor_blockers(sample)
            sample['stationary_sample'] = (
                not sample['sensor_blockers'] and odom is not None
                and odom[4] <= STILL_LINEAR and odom[5] <= STILL_ANGULAR
            )
            if check_services:
                odom_edge = sample['tf_edges']['odom->base_link']['age']
                map_edge = sample['tf_edges']['map->odom']['wall_age']
                # AMCL may future-date map->odom by its transform_tolerance.
                sample['frame_chain_observed'] = (
                    map_edge is not None and map_edge <= WALL_TIMEOUT_SEC
                    and odom_edge is not None and -FUTURE_TOL_SEC <= odom_edge <= MAX_AGE_SEC
                    and pose is not None
                )
                sample['amcl_initialized'] = (
                    tf.localized and amcl is not None and amcl['pose_valid'] and amcl['frame'] == 'map'
                    and tf.clock is not None and 0 < amcl['stamp'] <= tf.clock + FUTURE_TOL_SEC
                )
                for name, (client, future) in nav_checks.items():
                    if future is not None and future.done():
                        response = future.result() if not future.exception() else None
                        lifecycle[name] = (response.current_state.label if response else None, now)
                        future = None
                    if future is None and now + 0.2 < end and client.service_is_ready():
                        future = client.call_async(GetState.Request())
                    nav_checks[name] = client, future
                sample['nav2_lifecycle'] = {
                    name: state if now - received <= WALL_TIMEOUT_SEC else None
                    for name, (state, received) in lifecycle.items()
                }
                sample['move_to_available'] = None if move_client is None else move_client.server_is_ready()
                sample['move_to_error'] = move_to_error
                sample['unverified_gates'] = [
                    'localization_quality', 'fleet_online', 'observe_only',
                    'active_task_and_goal', 'route_clearance', 'ownership_and_reservations',
                ]
            yield sample
            previous_reason, next_sample = reason, now + 0.1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


def report(trace):
    counts = Counter()
    transitions = []
    sensor_blocker_counts = Counter()
    with trace.open() as stream:
        for line in stream:
            sample = json.loads(line)
            if 'stale_reason' not in sample:  # Preflight summary record
                continue
            reason = sample['stale_reason'] or 'fresh'
            counts[reason] += 1
            sensor_blocker_counts.update(sample['sensor_blockers'])
            if sample['stale_transition']:
                transitions.append({'wall_monotonic': sample['wall_monotonic'], 'reason': reason})
    if not counts:
        raise ValueError('trace contains no samples')
    print(json.dumps({'observation_only': True, 'samples_by_reason': counts,
                      'transitions': transitions,
                      'samples_by_sensor_blocker': sensor_blocker_counts}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', nargs='?', default='observe',
                        choices=('observe', 'preflight', 'report'))
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--trace', type=Path)
    parser.add_argument('--map', type=Path)
    parser.add_argument('--graph', type=Path)
    parser.add_argument('--evidence', type=Path)
    args = parser.parse_args()
    if args.mode == 'report':
        if args.trace is None:
            parser.error('report requires --trace')
        try:
            report(args.trace)
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))
        return 0
    if not 0 < args.seconds <= 3600:
        parser.error('seconds must be within (0, 3600]')
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) not in (
        ('141', 'LOCALHOST'), ('151', 'LOCALHOST'),
    ):
        parser.error('source scripts/env_poc.sh first')

    check_services = args.mode == 'preflight'
    waypoints = check_waypoints(args.map, args.graph, args.evidence) if check_services else None
    last_sample = None
    for sample in observe(args.seconds, check_services):
        print(json.dumps(sample, allow_nan=False), flush=True)
        last_sample = sample
    if check_services:
        result = preflight_result(last_sample, waypoints)
        print(json.dumps(result, allow_nan=False), flush=True)
        return 0 if result['verdict'] == 'PASS' else 1
    return 0
