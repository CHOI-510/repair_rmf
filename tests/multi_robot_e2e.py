#!/usr/bin/env python3
"""두 대: 관제 move_backend:=rmf → 실제 RMF(robot1 · robot2) → Fake MoveTo. 동시 transit 1대 제한과 영향 분리."""
import json
import math
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatusArray
from geometry_msgs.msg import PoseWithCovarianceStamped
from rcl_interfaces.srv import SetParameters
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.msg import SystemStatus
from repair_interfaces.srv import Summon
from rmf_task_msgs.msg import ApiRequest
from std_msgs.msg import String
from std_srvs.srv import SetBool

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
assert os.environ.get('ROS_DOMAIN_ID') == '141'
procs = []
ROBOTS = ('robot1', 'robot2')
PLACES = {'charge_A': (-15.5, -7.7), 'charge_B': (-12.5, -7.7), 'charge_C': (-15.5, -10.3), 'charge_D': (-12.5, -10.3)}


def launch(name, *cmd):
    log = (out / f'{name}.log').open('w')
    procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))


rclpy.init()
node = rclpy.create_node('multi_robot_e2e')
latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
pose, active, robot, tasks = {}, {}, {}, {}
overlap = []


def on_status(rid, msg):
    active[rid] = any(s.status in (1, 2, 3) for s in msg.status_list)
    if all(active.get(r) for r in ROBOTS):
        overlap.append(time.monotonic())


for rid in ROBOTS:
    node.create_subscription(PoseWithCovarianceStamped, f'/{rid}/amcl_pose',
                             lambda m, r=rid: pose.update({r: (m.pose.pose.position.x, m.pose.pose.position.y)}), 10)
    node.create_subscription(GoalStatusArray, f'/{rid}/move_to/_action/status',
                             lambda m, r=rid: on_status(r, m), latched)
node.create_subscription(String, '/repair_rmf/task_states',
                         lambda m: tasks.update({(d := json.loads(m.data))['booking']['id']: d.get('status')}), latched)
node.create_subscription(SystemStatus, '/control/status',
                         lambda m: robot.update({r.robot_id: r for r in m.robots}), 10)
summon = node.create_client(Summon, '/robot/summon')
estop = node.create_client(SetBool, '/control/estop')
api = node.create_publisher(ApiRequest, '/task_api_requests', latched)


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


def call(client, request):
    client.wait_for_service(timeout_sec=20)
    future = client.call_async(request)
    wait(future.done, client.srv_name)
    return future.result()


def speed(rid, value):
    client = node.create_client(SetParameters, f'/{rid}/fake_move_to_server/set_parameters')
    call(client, SetParameters.Request(parameters=[Parameter('speed', value=value).to_parameter_msg()]))


def send(rid, location):
    reply = call(summon, Summon.Request(robot_id=rid, location=location))
    assert reply.accepted, (rid, location, reply.message)


def at(rid, location):
    r = robot.get(rid)
    return (rid in pose and math.dist(pose[rid], PLACES[location]) < 0.2 and not active.get(rid)
            and r is not None and r.location == location and r.state != r.MOVING)


try:
    launch('pc_a', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1,robot2')
    launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'robots:=robot1,robot2',
           'config:=fake2', 'goal_timeout_sec:=60.0')
    wait(lambda: all(f'DIRECT_TASKS enabled robot={r}' in (out / 'rmf.log').read_text() for r in ROBOTS), 'enrollment')
    launch('control', 'ros2', 'run', 'repair_control', 'control_node', '--ros-args',
           '-p', 'move_backend:=rmf', '-p', 'robots:=robot1,robot2', '-p', f'db_path:={out}/control.db')
    wait(lambda: len(pose) == 2 and len(robot) == 2 and summon.service_is_ready(), 'control ready')
    settle(3)
    for rid in ROBOTS:
        speed(rid, 0.4)

    send('robot1', 'charge_C')
    send('robot2', 'charge_D')
    wait(lambda: at('robot1', 'charge_C') and at('robot2', 'charge_D'), 'both arrive')
    assert not overlap, 'both robots had an active goal'
    print(f'PASS multi move: both arrived one at a time tasks={tasks}', flush=True)

    send('robot1', 'charge_A')
    wait(lambda: active.get('robot1'), 'robot1 moving')
    send('robot2', 'charge_B')
    settle(1.5)
    assert not active.get('robot2') and math.dist(pose['robot2'], PLACES['charge_D']) < 0.05, pose
    # 관제를 거치지 않은 RMF 요청도 adapter 가 동시 이동을 막는다
    request_id = f'bypass-{uuid.uuid4()}'
    api.publish(ApiRequest(request_id=request_id, json_msg=json.dumps({
        'type': 'robot_task_request', 'fleet': 'repair', 'robot': 'robot2', 'request': {
            'category': 'compose', 'description': {'category': 'go_to_place', 'phases': [{'activity': {
                'category': 'go_to_place', 'description': {'one_of': [{'waypoint': 'charge_B'}]}}}]}}})))
    wait(lambda: tasks.get(request_id) == 'canceled', 'bypass canceled')
    assert not active.get('robot2') and math.dist(pose['robot2'], PLACES['charge_D']) < 0.05, pose
    print('PASS multi gate: robot2 waited; direct RMF request canceled by adapter', flush=True)
    wait(lambda: at('robot1', 'charge_A') and at('robot2', 'charge_B'), 'sequential arrival')
    assert not overlap

    send('robot1', 'charge_C')
    wait(lambda: active.get('robot1'), 'moving')
    send('robot2', 'charge_D')
    settle(1)
    assert call(estop, SetBool.Request(data=True)).success
    wait(lambda: not any(active.values()), 'stopped')
    settle(2)
    held = dict(pose)
    settle(3)
    assert all(math.dist(held[r], pose[r]) < 0.03 for r in ROBOTS) and not any(active.values())
    print(f'PASS multi estop: held at {held}', flush=True)
    assert call(estop, SetBool.Request(data=False)).success
    wait(lambda: at('robot1', 'charge_C') and at('robot2', 'charge_D'), 'resume')
    assert not overlap
    print('PASS multi resume: both arrived one at a time', flush=True)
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
