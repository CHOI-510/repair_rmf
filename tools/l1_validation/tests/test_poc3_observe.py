"""Exercise the PoC 3 command line against a local Fake robot1 stream."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest


def test_observe_and_report_fake_robot(tmp_path):
    if os.environ.get('L1_POC3_FAKE') != '1':
        pytest.skip('run the PoC 3 fixture inside a network-isolated container')
    assert os.environ.get('ROS_DOMAIN_ID') in ('141', '151')
    assert os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') == 'LOCALHOST'

    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
    from nav_msgs.msg import Odometry
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from rosgraph_msgs.msg import Clock
    from tf2_msgs.msg import TFMessage

    cli = Path(__file__).resolve().parents[1] / 'verify_poc3.py'
    trace = tmp_path / 'trace.jsonl'
    rclpy.init(args=[])
    node = rclpy.create_node('l1_poc3_fake')
    try:
        clock = node.create_publisher(Clock, '/clock', 10)
        tf = node.create_publisher(TFMessage, '/robot1/tf', 10)
        odom = node.create_publisher(Odometry, '/robot1/odometry/filtered', 10)
        amcl = node.create_publisher(
            PoseWithCovarianceStamped, '/robot1/amcl_pose',
            QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL),
        )
        localization = PoseWithCovarianceStamped()
        localization.header.frame_id = 'map'
        amcl.publish(localization)
        with trace.open('w') as stream, subprocess.Popen(
            [sys.executable, str(cli), 'observe', '--seconds', '12'], stdout=stream,
        ) as child:
            start = time.monotonic()
            while child.poll() is None and time.monotonic() - start < 16:
                elapsed = time.monotonic() - start
                tick = Clock()
                sim_time = 10 + elapsed if elapsed < 7 else 17 if elapsed < 9 else 1 + elapsed - 9
                stamp_ns = int(sim_time * 1e9)
                tick.clock.sec, tick.clock.nanosec = divmod(stamp_ns, 10**9)
                clock.publish(tick)
                if elapsed < 5 or elapsed >= 7:
                    transform = TransformStamped()
                    transform.header.frame_id = 'map'
                    transform.header.stamp = tick.clock
                    transform.child_frame_id = 'base_link'
                    transform.transform.translation.x = 1.0
                    transform.transform.rotation.w = 1.0
                    tf.publish(TFMessage(transforms=[transform]))
                if not 3 <= elapsed < 5:
                    message = Odometry()
                    message.header.stamp = tick.clock
                    message.header.frame_id = 'odom'
                    message.child_frame_id = 'base_link'
                    odom.publish(message)
                time.sleep(.04)
            if child.poll() is None:
                child.kill()
            assert child.wait() == 0
        samples = [json.loads(line) for line in trace.read_text().splitlines()]
        assert any(s['pose'] == [1., 0., 0.] and s['odom_wall_age'] is not None for s in samples)
        summary = json.loads(subprocess.check_output(
            [sys.executable, str(cli), 'report', '--trace', str(trace)], text=True,
        ))
        reasons = [entry['reason'] for entry in summary['transitions']]
        assert 'fresh' in reasons
        assert 'tf_stale' in reasons[reasons.index('fresh') + 1:]
        assert any(not s['sensor_blockers'] for s in samples)
        assert any(s['stale_reason'] == '' and s['sensor_blockers'] == ['odom_unavailable_or_stale']
                   for s in samples)
        assert any('clock_not_advancing_or_ambiguous' in s['sensor_blockers']
                   and s['clock_publishers'] == 1 and s['ros_time'] == 17 for s in samples)
        assert any(s['clock_resets'] and not s['localized'] for s in samples)
        blocked = subprocess.run(
            [sys.executable, str(cli), 'preflight', '--seconds', '.3'],
            text=True, capture_output=True, timeout=5,
        )
        assert blocked.returncode == 1
        sample = json.loads(blocked.stdout.splitlines()[-1])
        assert 'amcl' in sample['nav2_lifecycle']
        assert 'ownership_and_reservations' in sample['unverified_gates']
        for mode in ('move', 'cancel'):
            command = subprocess.run([sys.executable, str(cli), mode],
                                     capture_output=True, timeout=5)
            assert command.returncode == 2
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
