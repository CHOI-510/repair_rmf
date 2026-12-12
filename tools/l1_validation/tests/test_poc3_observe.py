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
    assert os.environ.get('ROS_DOMAIN_ID') == '141'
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
            [sys.executable, str(cli), 'observe', '--seconds', '5'], stdout=stream,
        ) as child:
            start = time.monotonic()
            while child.poll() is None and time.monotonic() - start < 8:
                elapsed = time.monotonic() - start
                if elapsed < 2.5:
                    tick = Clock()
                    stamp_ns = int((10 + elapsed) * 1e9)
                    tick.clock.sec, tick.clock.nanosec = divmod(stamp_ns, 10**9)
                    clock.publish(tick)
                    transform = TransformStamped()
                    transform.header.frame_id = 'map'
                    transform.header.stamp = tick.clock
                    transform.child_frame_id = 'base_link'
                    transform.transform.translation.x = 1.0
                    transform.transform.rotation.w = 1.0
                    tf.publish(TFMessage(transforms=[transform]))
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
        assert 'clock_stopped' in reasons[reasons.index('fresh') + 1:]
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
