"""Exercise real tf2 lookup and robot namespace isolation with local Fake publishers."""
import os
import time

import pytest

from repair_rmf.tf_pose import attach


def test_robot1_tf_namespace_and_localization():
    if os.environ.get('L1_ROS_FIXTURE') != '1':
        pytest.skip('run verify_l1.sh ros-tf in an isolated DDS session')
    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
    from rosgraph_msgs.msg import Clock
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from tf2_msgs.msg import TFMessage

    rclpy.init(args=[])
    node = rclpy.create_node('l1_fake_tf_test')
    state = attach(node, 'robot1')
    clock = node.create_publisher(Clock, '/clock', 10)
    tf1 = node.create_publisher(TFMessage, '/robot1/tf', 10)
    tf2 = node.create_publisher(TFMessage, '/robot2/tf', 10)
    localization = node.create_publisher(PoseWithCovarianceStamped, '/robot1/amcl_pose', QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def wait_for(condition):
        end = time.monotonic() + 3
        while not condition() and time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.02)
        assert condition()

    def transform(parent, x):
        tf = TransformStamped()
        tf.header.frame_id = parent
        tf.header.stamp.sec = 10
        tf.child_frame_id = 'base_link'
        tf.transform.translation.x = float(x)
        tf.transform.rotation.w = 1.0
        return TFMessage(transforms=[tf])

    try:
        wait_for(lambda: all(pub.get_subscription_count() == 1 for pub in (clock, tf1, localization)))
        tick = Clock()
        tick.clock.sec = 10
        clock.publish(tick)
        wait_for(lambda: state.clock == 10)
        tf2.publish(transform('map', 99))
        tf1.publish(transform('wrong_map', 5))
        pose = PoseWithCovarianceStamped()
        pose.header.frame_id = 'map'
        localization.publish(pose)
        wait_for(lambda: state.localized)
        assert state.stale_reason() == 'no_tf'
        tf1.publish(transform('map', 1))
        wait_for(lambda: state.get() == (1., 0., 0.))
        assert tf2.get_subscription_count() == 0
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
