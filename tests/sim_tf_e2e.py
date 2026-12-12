#!/usr/bin/env python3
"""sim time(1.8배속) + TF 위치 소스 + 실제 RMF + Fake MoveTo. Isaac 없이 adapter 의 PoC 3 경로를 검사한다.

Fake 이므로 Isaac · Nav2 · 좌표 정합의 근거가 아니다. 도메인 141 · 격리 컨테이너 전용.
사용: sim_tf_e2e.py <결과 디렉터리>   (world 는 이 파일이 하위 프로세스로 띄우는 내부 모드)
"""
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from std_msgs.msg import String

SPEED_FACTOR = 1.8
START = (-15.5, -7.7, 0.0)
LATCHED = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def world():
    from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
    from nav_msgs.msg import Odometry
    from rclpy.action import ActionServer, CancelResponse
    from rclpy.callback_groups import ReentrantCallbackGroup
    from rclpy.executors import MultiThreadedExecutor
    from repair_interfaces.action import MoveTo
    from rosgraph_msgs.msg import Clock
    from tf2_msgs.msg import TFMessage

    rclpy.init()
    node = rclpy.create_node('fake_sim_world')
    state = {'t': 10.0, 'pose': list(START), 'v': 0.0, 'paused': False, 'odom': True, 'last': time.monotonic()}
    clock = node.create_publisher(Clock, '/clock', qos_profile_sensor_data)
    tf = node.create_publisher(TFMessage, '/robot1/tf', 100)
    odom = node.create_publisher(Odometry, '/robot1/odometry/filtered', qos_profile_sensor_data)
    amcl = node.create_publisher(PoseWithCovarianceStamped, '/robot1/amcl_pose', LATCHED)

    def stamp():
        sec = int(state['t'])
        return sec, int((state['t'] - sec) * 1e9)

    def transform(parent, child, x, y, yaw):
        t = TransformStamped()
        t.header.stamp.sec, t.header.stamp.nanosec = stamp()
        t.header.frame_id, t.child_frame_id = parent, child
        t.transform.translation.x, t.transform.translation.y = x, y
        t.transform.rotation.z, t.transform.rotation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return t

    def step():
        now = time.monotonic()
        if not state['paused']:
            state['t'] += (now - state['last']) * SPEED_FACTOR
        state['last'] = now
        msg = Clock()
        msg.clock.sec, msg.clock.nanosec = stamp()
        clock.publish(msg)      # pause 중에도 같은 값을 계속 발행
        if state['paused']:
            return
        x, y, yaw = state['pose']
        tf.publish(TFMessage(transforms=[transform('map', 'odom', 0.0, 0.0, 0.0),
                                         transform('odom', 'base_link', x, y, yaw)]))
        if state['odom']:
            o = Odometry()
            o.header.stamp.sec, o.header.stamp.nanosec = stamp()
            o.header.frame_id, o.child_frame_id = 'odom', 'base_link'
            o.twist.twist.linear.x = state['v']
            odom.publish(o)

    def fault(msg):
        key, value = {'pause': ('paused', True), 'resume': ('paused', False),
                      'odom_off': ('odom', False), 'odom_on': ('odom', True)}[msg.data]
        state[key] = value

    def execute(goal):
        g, dt = goal.request, 0.02
        while rclpy.ok():
            if goal.is_cancel_requested:
                state['v'] = 0.0
                goal.canceled()
                return MoveTo.Result(success=False)
            x, y, _ = state['pose']
            dist = math.hypot(g.x - x, g.y - y)
            if dist < 0.02:
                break
            time.sleep(dt)
            if state['paused']:
                continue
            move = min(dist, 0.5 * dt * SPEED_FACTOR)
            state['v'] = 0.5
            state['pose'][0] += (g.x - x) / dist * move
            state['pose'][1] += (g.y - y) / dist * move
        state['v'] = 0.0
        state['pose'][2] = g.yaw
        goal.succeed()
        return MoveTo.Result(success=True)

    group = ReentrantCallbackGroup()
    node.create_timer(0.01, step, callback_group=group)
    node.create_subscription(String, '/test/fault', fault, 10, callback_group=group)
    ActionServer(node, MoveTo, '/robot1/move_to', execute, callback_group=group,
                 cancel_callback=lambda _goal: CancelResponse.ACCEPT)
    first = PoseWithCovarianceStamped()
    first.header.frame_id = 'map'
    amcl.publish(first)
    executor = MultiThreadedExecutor(4)
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass


def main():
    from action_msgs.msg import GoalStatusArray
    from ament_index_python.packages import get_package_share_directory
    from rmf_task_msgs.msg import ApiRequest, ApiResponse

    assert os.environ.get('ROS_DOMAIN_ID') == '141'
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    share = Path(get_package_share_directory('repair_rmf'))
    procs = []

    def launch(name, *cmd):
        log = (out / f'{name}.log').open('w')
        procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))

    rclpy.init()
    node = rclpy.create_node('sim_tf_e2e')
    seen = {'tasks': {}, 'responses': {}, 'goals': {}}
    node.create_subscription(String, '/repair_rmf/task_states',
                             lambda m: seen['tasks'].update({(d := json.loads(m.data))['booking']['id']: d.get('status')}),
                             LATCHED)
    node.create_subscription(ApiResponse, '/task_api_responses',
                             lambda m: seen['responses'].update({m.request_id: json.loads(m.json_msg)}), LATCHED)
    node.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status',
                             lambda m: seen['goals'].update({bytes(s.goal_info.goal_id.uuid): s.status
                                                             for s in m.status_list}), LATCHED)
    requests = node.create_publisher(ApiRequest, '/task_api_requests', LATCHED)
    faults = node.create_publisher(String, '/test/fault', 10)

    def log():
        return (out / 'adapter.log').read_text()

    def wait(cond, label, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.05)
            value = cond()
            if value:
                return value
        raise TimeoutError(label)

    def settle(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            rclpy.spin_once(node, timeout_sec=0.05)

    def fault(name):
        faults.publish(String(data=name))

    poc3 = str(Path(__file__).resolve().parents[1] / 'scripts/poc3.py')

    def watch(mode, target):
        err = out / f'watch-{mode}.log'
        procs.append(subprocess.Popen(
            [sys.executable, poc3, 'watch', '--mode', mode, '--target', *map(str, target), '--out', str(out)],
            stdout=subprocess.DEVNULL, stderr=err.open('w'), start_new_session=True))
        wait(lambda: 'READY' in err.read_text(), f'{mode} watcher ready')
        return procs[-1]

    def verdict(proc, mode):
        wait(lambda: proc.poll() is not None, f'{mode} watcher')
        result = json.loads((out / f'watch-{mode}.json').read_text())
        assert proc.returncode == 0 and result['verdict'] == 'PASS', result
        print(f'PASS sim judge {mode}', flush=True)

    def go(waypoint):
        msg = ApiRequest()
        msg.request_id = f'sim-{waypoint}-{time.monotonic_ns()}'
        msg.json_msg = json.dumps({'type': 'robot_task_request', 'fleet': 'repair', 'robot': 'robot1', 'request': {
            'category': 'compose', 'description': {'category': 'go_to_place', 'phases': [{'activity': {
                'category': 'go_to_place', 'description': {'one_of': [{'waypoint': waypoint}]}}}]}}})
        requests.publish(msg)
        reply = wait(lambda: seen['responses'].get(msg.request_id), 'task response')
        assert reply['success'], reply
        return reply['state']['booking']['id']

    def active():
        return any(s in (1, 2, 3) for s in seen['goals'].values())

    def done(task, status):
        wait(lambda: seen['tasks'].get(task) == status and not active(), f'{task} {status}')

    def fresh_since(mark):
        wait(lambda: 'DIRECT_TASKS enabled' in log()[mark:], 'recover')

    try:
        launch('world', sys.executable, __file__, 'world')
        launch('schedule', 'ros2', 'run', 'rmf_traffic_ros2', 'rmf_traffic_schedule',
               '--ros-args', '-p', 'use_sim_time:=true')
        launch('relay', 'ros2', 'run', 'repair_rmf', 'task_state_relay')
        launch('adapter', 'ros2', 'run', 'repair_rmf', 'adapter', '--ros-args',
               '-p', f'graph_file:={share}/config/fake.graph.yaml',
               '-p', f'fleet_file:={share}/config/fake.fleet.yaml',
               '-p', 'server_uri:=ws://127.0.0.1:7878/_internal', '-p', 'pose_source:=tf',
               '-p', 'use_sim_time:=true', '-p', 'goal_timeout_sec:=30.0')
        wait(lambda: (out / 'adapter.log').exists() and 'DIRECT_TASKS enabled' in log(), 'enrollment')
        settle(3)

        # preflight 는 Nav2 lifecycle 과 실측 graph 가 없는 이 환경에서 반드시 FAIL 이어야 한다
        code = subprocess.run([sys.executable, poc3, 'preflight', '--graph', str(share / 'config/fake.graph.yaml'),
                               '--seconds', '3', '--out', str(out)], stdout=subprocess.DEVNULL, timeout=60).returncode
        preflight = json.loads((out / 'preflight.json').read_text())
        assert code == 1 and preflight['verdict'] == 'BLOCKED', preflight
        gates = preflight['gates']
        assert not gates['graph_measured'] and not gates['nav2_lifecycle_active'], gates
        assert gates['pose_and_odom_fresh'] and gates['stationary'] and gates['move_to_server'], gates
        print('PASS sim preflight: closed without measured graph and Nav2', flush=True)

        watcher = watch('move', (-12.5, -7.7, 0.0))
        task = go('test_goal')
        done(task, 'completed')
        assert 'MOVE_COMPLETE' in log()
        verdict(watcher, 'move')
        print('PASS sim move: completed', flush=True)

        watcher = watch('cancel', (-15.5, -7.7, 0.0))
        task = go('charge_A')
        wait(active, 'moving')
        settle(1)
        msg = ApiRequest()
        msg.request_id = f'sim-cancel-{time.monotonic_ns()}'
        msg.json_msg = json.dumps({'type': 'cancel_task_request', 'task_id': task})
        requests.publish(msg)
        done(task, 'canceled')
        assert 5 in seen['goals'].values()
        verdict(watcher, 'cancel')
        print('PASS sim cancel: task canceled, goal canceled', flush=True)

        for name, reason, restore in (('odom_off', 'odom_stale', 'odom_on'), ('pause', 'clock_stopped', 'resume')):
            settle(2)
            task = go('test_goal' if name == 'odom_off' else 'charge_A')
            wait(active, 'moving')
            settle(0.5)
            mark = len(log())
            fault(name)
            wait(lambda: f'TF_POSE {reason}' in log()[mark:], reason)
            wait(lambda: not active(), f'goal terminal after {name}')
            fault(restore)
            done(task, 'canceled')
            fresh_since(mark)
            print(f'PASS sim {name}: {reason}, task canceled, recovered', flush=True)

        settle(2)
        done(go('test_goal'), 'completed')
        print('PASS sim move after recovery: completed', flush=True)
    finally:
        for p in reversed(procs):
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGINT)
        for p in procs:
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    world() if sys.argv[1] == 'world' else main()
