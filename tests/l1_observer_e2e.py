"""Exercise the PoC 3 command line against a local Fake robot1 stream."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from test_l1_preflight import synthetic_evidence  # noqa: F401


@pytest.mark.parametrize('mode', ['observe', 'preflight-pass', 'preflight-blocked'])
def test_observe_and_report_fake_robot(tmp_path, mode, synthetic_evidence):
    if os.environ.get('L1_POC3_FAKE') != '1':
        pytest.skip('run the PoC 3 fixture inside a network-isolated container')
    assert os.environ.get('ROS_DOMAIN_ID') in ('141', '151')
    assert os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') == 'LOCALHOST'

    import rclpy
    from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
    from lifecycle_msgs.msg import State
    from lifecycle_msgs.srv import GetState
    from nav_msgs.msg import Odometry
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from rosgraph_msgs.msg import Clock
    from tf2_msgs.msg import TFMessage

    cli = Path(__file__).resolve().parents[1] / 'scripts' / 'verify_poc3.py'
    healthy = mode != 'observe'
    # Source observer needs only Jazzy. Preflight additionally needs the MoveTo overlay.
    env = os.environ.copy()
    if not healthy:
        # ROS's own Python paths still come from the sourced underlay.
        env['PYTHONPATH'] = os.environ['L1_JAZZY_PYTHONPATH']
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
        localization.header.stamp.sec = 10
        localization.pose.pose.orientation.w = 1.0
        amcl.publish(localization)
        if healthy:
            from rclpy.action import ActionServer
            from rclpy.action.server import GoalResponse
            from repair_interfaces.action import MoveTo

            def reject(_goal):
                return GoalResponse.REJECT

            action = ActionServer(node, MoveTo, '/robot1/move_to',
                                  execute_callback=lambda _: MoveTo.Result(), goal_callback=reject)

            def active(_request, response):
                response.current_state.id = State.PRIMARY_STATE_ACTIVE
                response.current_state.label = 'active'
                return response

            for name in ('map_server', 'amcl', 'controller_server', 'planner_server',
                         'bt_navigator', 'velocity_smoother', 'collision_monitor'):
                node.create_service(GetState, f'/robot1/{name}/get_state', active)
        if healthy:
            map_path, graph_path, evidence_path, evidence = synthetic_evidence
            if mode == 'preflight-blocked':
                del evidence['waypoints']['charge_B']
                evidence_path.write_text(json.dumps(evidence))
            command = ['preflight', '--seconds', '2.5', '--map', str(map_path),
                       '--graph', str(graph_path), '--evidence', str(evidence_path)]
        else:
            command = ['observe', '--seconds', '12']
        with trace.open('w') as stream, subprocess.Popen(
            [sys.executable, str(cli), *command], stdout=stream, cwd=tmp_path, env=env,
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
                    if healthy:
                        transform.child_frame_id = 'odom'
                        odom_tf = TransformStamped()
                        odom_tf.header.frame_id = 'odom'
                        odom_tf.header.stamp = tick.clock
                        odom_tf.child_frame_id = 'base_link'
                        odom_tf.transform.rotation.w = 1.0
                        tf.publish(TFMessage(transforms=[transform, odom_tf]))
                    else:
                        tf.publish(TFMessage(transforms=[transform]))
                if not 3 <= elapsed < 5:
                    message = Odometry()
                    message.header.stamp = tick.clock
                    message.header.frame_id = 'odom'
                    message.child_frame_id = 'base_link'
                    odom.publish(message)
                if healthy:
                    rclpy.spin_once(node, timeout_sec=.01)
                time.sleep(.04)
            if child.poll() is None:
                child.kill()
            assert child.wait() == (1 if mode == 'preflight-blocked' else 0)
        samples = [json.loads(line) for line in trace.read_text().splitlines()]
        assert any(s['pose'] == [1., 0., 0.] and s['odom_wall_age'] is not None for s in samples)
        if healthy:
            summary = samples.pop()
            expected = 'PASS' if mode == 'preflight-pass' else 'BLOCKED'
            assert summary['verdict'] == expected
            assert summary['blockers'] == ([] if expected == 'PASS' else ['charge_B_measurement_missing'])
            live = summary['live']
            assert not live['sensor_blockers']
            assert set(live['nav2_lifecycle'].values()) == {'active'}
            assert live['move_to_available'] is True
            assert live['frame_chain_observed'] and live['stationary_sample']
            assert live['amcl_initialized'] and live['amcl']['frame'] == 'map'
            action.destroy()
            assert all(s['unverified_gates'] for s in samples)
            return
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
        result = json.loads(blocked.stdout.splitlines()[-1])
        assert result['verdict'] == 'BLOCKED'
        assert 'charge_B_measurement_missing' in result['blockers']
        sample = result['live']
        assert 'ownership_and_reservations' in sample['unverified_gates']
        for mode in ('move', 'cancel'):
            command = subprocess.run([sys.executable, str(cli), mode],
                                     capture_output=True, timeout=5)
            assert command.returncode == 2
    finally:
        node.destroy_node()
        rclpy.try_shutdown()
