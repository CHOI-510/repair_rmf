#!/usr/bin/env python3
"""Run real RMF plus the upstream repair fake, with a local status sink."""
import argparse
import json
import math
import os
import re
import signal
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path

import rclpy
import uvicorn
from geometry_msgs.msg import PoseWithCovarianceStamped
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from rclpy.qos import DurabilityPolicy, QoSProfile
from rmf_task_msgs.msg import ApiRequest, ApiResponse

TERMINAL = {'completed', 'failed', 'canceled', 'killed'}


class Probe:
    def __init__(self):
        self.node = rclpy.create_node('repair_rmf_poc1_probe')
        qos = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.requests = self.node.create_publisher(ApiRequest, '/task_api_requests', qos)
        self.node.create_subscription(ApiResponse, '/task_api_responses', self.reply, qos)
        self.node.create_subscription(
            PoseWithCovarianceStamped, '/robot1/amcl_pose', self.pose_callback, 10
        )
        self.params = self.node.create_client(
            SetParameters, '/robot1/fake_move_to_server/set_parameters'
        )
        self.responses = {}
        self.fleet = {}
        self.tasks = {}
        self.pose = None
        self.samples = []

    def reply(self, msg):
        self.responses[msg.request_id] = json.loads(msg.json_msg)

    def pose_callback(self, msg):
        p = msg.pose.pose.position
        self.pose = (p.x, p.y)
        self.samples.append((time.monotonic(), self.pose))

    async def receive(self, scope, receive, send):
        if scope['type'] != 'websocket':
            return
        await receive()
        await send({'type': 'websocket.accept'})
        while True:
            event = await receive()
            if event['type'] == 'websocket.disconnect':
                return
            update = json.loads(event.get('text') or event.get('bytes'))
            data = update.get('data', {})
            if update.get('type') == 'fleet_state_update':
                self.fleet = data
            elif update.get('type') == 'task_state_update':
                self.tasks[data['booking']['id']] = data

    def wait(self, check, label, timeout=20):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            rclpy.spin_once(self.node, timeout_sec=0.05)
            result = check()
            if result:
                return result
        raise TimeoutError(label)

    def send(self, payload):
        req = ApiRequest(request_id=f'poc1-{uuid.uuid4()}', json_msg=json.dumps(payload))
        self.requests.publish(req)
        return req.request_id

    def submit(self, waypoint, accept=True):
        req_id = self.send({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': 'robot1',
            'request': {
                'category': 'compose',
                'description': {'category': 'go_to_place', 'phases': [{'activity': {
                    'category': 'go_to_place', 'description': {'one_of': [{'waypoint': waypoint}]},
                }}]},
            },
        })
        response = self.wait(lambda: self.responses.get(req_id), 'direct task response')
        print(f'DIRECT_RESPONSE waypoint={waypoint} response={response}', flush=True)
        assert response.get('success') is accept, response
        return response['state']['booking']['id'] if accept else None

    def terminal(self, task_id):
        state = self.tasks.get(task_id, {})
        return state if state.get('status') in TERMINAL else None

    def set_fake(self, name, number):
        request = SetParameters.Request(parameters=[Parameter(
            name=name, value=ParameterValue(
                type=ParameterType.PARAMETER_DOUBLE, double_value=number
            )
        )])
        future = self.params.call_async(request)
        self.wait(future.done, f'parameter {name}')
        assert future.result().results[0].successful

    def scenario(self, case, log_path):
        self.wait(
            lambda: self.fleet.get('robots', {}).get('robot1') and self.pose
            and 'DIRECT_TASKS enabled' in log_path.read_text(),
            'robot1 registration and pose from real RMF', timeout=35,
        )
        robot = self.fleet['robots']['robot1']
        assert robot['battery'] == 1.0, robot
        start = self.pose
        if case in {'cancel', 'stale'}:
            self.set_fake('speed', 0.20)
        elif case == 'failure':
            self.set_fake('fail_rate', 1.0)

        task_id = self.submit('test_goal')
        self.wait(lambda: 'GOAL_ACCEPTED' in log_path.read_text(), 'actual Action goal acceptance')
        if case == 'cancel':
            self.wait(lambda: math.dist(start, self.pose) >= 0.12, 'movement before cancel')
            cancel = self.send({'type': 'cancel_task_request', 'task_id': task_id})
            acknowledgment = self.wait(lambda: self.responses.get(cancel), 'RMF cancel response')
            assert acknowledgment.get('success'), acknowledgment
        if case == 'stale':
            self.wait(lambda: math.dist(start, self.pose) >= 0.12, 'movement before stale pose')
            match = re.search(
                r'\[fake_move_to_server-\d+\]: process started with pid \[(\d+)\]',
                log_path.read_text(),
            )
            assert match, 'fake process PID not found'
            fake_pid = int(match[1])
            os.kill(fake_pid, signal.SIGSTOP)
            try:
                self.wait(lambda: 'STOP reason=stale_pose' in log_path.read_text(), 'stale watchdog')
                self.wait(lambda: 'DIRECT_TASKS disabled' in log_path.read_text(), 'decommission')
                self.submit('charge_A', accept=False)
                self.wait(lambda: self.terminal(task_id), 'RMF stale cancellation')
            finally:
                os.kill(fake_pid, signal.SIGCONT)

        state = self.wait(lambda: self.terminal(task_id), f'{case} task terminal', timeout=35)
        assignee = state.get('assigned_to', {})
        assert assignee.get('name') == 'robot1', state
        if case == 'success':
            assert state['status'] == 'completed', state
            self.wait(lambda: 'MOVE_COMPLETE' in log_path.read_text(), 'verified movement completion')
            assert math.dist(start, self.pose) >= 2.8, self.pose
            assert math.dist(self.pose, (-12.5, -7.7)) <= 0.12, self.pose
        else:
            assert state['status'] == 'canceled', state
            expected = {'cancel': 'rmf_stop', 'failure': 'move_to_failed',
                        'timeout': 'goal_timeout', 'stale': 'stale_pose'}[case]
            self.wait(lambda: f'STOP reason={expected}' in log_path.read_text(), expected)
            status = 6 if case == 'failure' else 5
            self.wait(lambda: f'status={status} success=False' in log_path.read_text(), 'Action terminal')
            assert 'MOVE_COMPLETE' not in log_path.read_text()
            if case != 'failure':
                # Require several fresh pose messages with bounded movement after terminal.
                marker = time.monotonic()
                self.wait(lambda: len([p for t, p in self.samples if t > marker]) >= 5,
                          'fresh pose after cancel')
                stationary = [p for t, p in self.samples if t > marker]
                assert max(math.dist(stationary[0], pose) for pose in stationary) < 0.025
        if case == 'stale':
            self.wait(lambda: log_path.read_text().count('DIRECT_TASKS enabled') >= 2,
                      'robot re-commissioned after fresh pose and terminal cancellation')
        assert log_path.read_text().count('GOAL_ACCEPTED task=') == 1, 'duplicate Action goal'
        peak = max(math.dist(start, point) for _, point in self.samples)
        print(f'PASS {case}: task={task_id} status={state["status"]} '
              f'robot=robot1 max_displacement_m={peak:.3f} pose={self.pose}', flush=True)


def launch_case(case, output):
    rclpy.init()
    probe = Probe()
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(
        probe.receive, interface='asgi3', ws='wsproto', lifespan='off', log_level='warning'
    ))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
    thread.start()
    launch_log = output / f'{case}.launch.log'
    try:
        probe.wait(lambda: server.started, 'loopback WebSocket sink')
        with launch_log.open('w') as stream:
            process = subprocess.Popen([
                'ros2', 'launch', 'repair_rmf', 'poc1.launch.py',
                f'server_uri:=ws://127.0.0.1:{listener.getsockname()[1]}/_internal',
                f'goal_timeout_sec:={2.0 if case == "timeout" else 12.0}',
            ], stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                probe.scenario(case, launch_log)
            finally:
                if process.poll() is None:
                    process.send_signal(signal.SIGINT)
                try:
                    code = process.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
                    raise RuntimeError(f'{case}: launch timeout during shutdown')
                text = launch_log.read_text()
                assert code == 0 and 'process has died' not in text and 'escalating to' not in text, (
                    f'{case}: abnormal shutdown ({code}), see {launch_log}'
                )
                assert text.count('process has finished cleanly') == 3, text[-2500:]
                print(f'PASS {case}: all three launch processes exited cleanly', flush=True)
    finally:
        server.should_exit = True
        thread.join(4)
        listener.close()
        probe.node.destroy_node()
        rclpy.try_shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=['success', 'cancel', 'failure', 'timeout', 'stale', 'all'],
                        default='all')
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if os.environ.get('ROS_DOMAIN_ID') != '141' or os.environ.get(
        'ROS_AUTOMATIC_DISCOVERY_RANGE'
    ) != 'LOCALHOST':
        parser.error('use isolated domain 141 and LOCALHOST discovery')
    args.evidence.mkdir(parents=True, exist_ok=True)
    cases = ['success', 'cancel', 'failure', 'timeout', 'stale'] if args.case == 'all' else [args.case]
    for case in cases:
        launch_case(case, args.evidence)


if __name__ == '__main__':
    main()
