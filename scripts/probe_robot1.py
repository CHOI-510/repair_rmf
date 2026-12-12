#!/usr/bin/env python3
"""robot1 상태 관측 (명령 발행 없음): clock, scan, odom, amcl_pose, TF, QoS, goal 상태."""
import argparse, json, math, time

import rclpy
from nav_msgs.msg import Odometry
from geometry_msgs.msg import PoseWithCovarianceStamped
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from rosgraph_msgs.msg import Clock
from sensor_msgs.msg import LaserScan
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer


def yaw(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seconds', type=float, default=15.0)
    ap.add_argument('--out')
    args = ap.parse_args()
    rclpy.init()
    node = Node('rmf_probe')
    seen = {}
    buf = Buffer()

    def note(key, msg=None, **extra):
        s = seen.setdefault(key, {'count': 0, 'first_wall': time.monotonic()})
        s['count'] += 1
        s['last_wall'] = time.monotonic()
        stamp = getattr(getattr(msg, 'header', None), 'stamp', None)
        if stamp is not None:
            t = stamp.sec + stamp.nanosec * 1e-9
            s.setdefault('first_stamp', t)
            s.update(last_stamp=t, frame=msg.header.frame_id)
        s.update(extra)

    def clock(m):
        t = m.clock.sec + m.clock.nanosec * 1e-9
        s = seen.get('clock', {})
        note('clock', first_t=s.get('first_t', t), last_t=t,
             backwards=s.get('backwards', 0) + int(t < s.get('last_t', t)))

    def pose(key):
        def cb(m):
            p = m.pose.pose
            note(key, m, x=p.position.x, y=p.position.y, yaw=yaw(p.orientation))
        return cb

    def tf(static):
        def cb(m):
            for t in m.transforms:
                (buf.set_transform_static if static else buf.set_transform)(t, 'probe')
        return cb

    latched = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                         reliability=ReliabilityPolicy.RELIABLE)
    node.create_subscription(Clock, '/clock', clock, qos_profile_sensor_data)
    node.create_subscription(LaserScan, '/robot1/scan', lambda m: note('scan', m), qos_profile_sensor_data)
    node.create_subscription(Odometry, '/robot1/odom', pose('odom'), qos_profile_sensor_data)
    node.create_subscription(Odometry, '/robot1/odometry/filtered', pose('odom_filtered'), qos_profile_sensor_data)
    node.create_subscription(PoseWithCovarianceStamped, '/robot1/amcl_pose', pose('amcl_pose'), latched)
    node.create_subscription(TFMessage, '/robot1/tf', tf(False), 100)
    node.create_subscription(TFMessage, '/robot1/tf_static', tf(True), latched)

    end = time.monotonic() + args.seconds
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)

    now = time.monotonic()
    for s in seen.values():
        s['wall_hz'] = round((s['count'] - 1) / max(s['last_wall'] - s['first_wall'], 1e-6), 2)
        s['age_wall_s'] = round(now - s.pop('last_wall'), 3)
        s.pop('first_wall')
    result = {'topics': seen}
    try:
        t = buf.lookup_transform('map', 'base_link', Time(), Duration(seconds=0))
        result['tf_map_base_link'] = {
            'x': t.transform.translation.x, 'y': t.transform.translation.y,
            'yaw': yaw(t.transform.rotation),
            'stamp': t.header.stamp.sec + t.header.stamp.nanosec * 1e-9}
    except Exception as error:
        result['tf_map_base_link'] = str(error)
    result['amcl_publishers'] = [
        {'node': i.node_name, 'reliability': i.qos_profile.reliability.name,
         'durability': i.qos_profile.durability.name}
        for i in node.get_publishers_info_by_topic('/robot1/amcl_pose')]
    result['clock_publishers'] = [i.node_name for i in node.get_publishers_info_by_topic('/clock')]
    result['nodes'] = sorted(f'{ns.rstrip("/")}/{n}' for n, ns in node.get_node_names_and_namespaces())
    text = json.dumps(result, indent=1, ensure_ascii=False)
    print(text)
    if args.out:
        with open(args.out, 'w', encoding='utf-8') as f:
            f.write(text + '\n')
    node.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
