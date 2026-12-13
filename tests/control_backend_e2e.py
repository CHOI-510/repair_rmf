#!/usr/bin/env python3
"""관제 move_backend:=rmf (또는 fsm) → 실제 RMF → Fake MoveTo. 소환 · 복귀 · 비상정지 정지 확인."""
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatusArray
from ament_index_python.packages import get_package_prefix
from geometry_msgs.msg import PoseWithCovarianceStamped
from rcl_interfaces.srv import SetParameters
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.msg import SystemStatus
from repair_interfaces.srv import Summon
from std_msgs.msg import String
from std_srvs.srv import SetBool

backend = sys.argv[1]
out = Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
assert os.environ.get('ROS_DOMAIN_ID') == '141'
procs = []


def launch(name, *cmd):
    log = (out / f'{name}.log').open('w')
    procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))


rclpy.init()
node = rclpy.create_node('control_backend_e2e')
seen = {'pose': None, 'robot': None, 'tasks': {}, 'active': False, 'goals': set()}
latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def on_pose(m):
    seen['pose'] = (m.pose.pose.position.x, m.pose.pose.position.y)


def on_status(m):
    seen['active'] = any(s.status in (1, 2, 3) for s in m.status_list)
    seen['goals'] |= {bytes(s.goal_info.goal_id.uuid).hex() for s in m.status_list}


def on_task(m):
    d = json.loads(m.data)
    seen['tasks'][d['booking']['id']] = d.get('status')


node.create_subscription(PoseWithCovarianceStamped, '/robot1/amcl_pose', on_pose, 10)
node.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status', on_status, latched)
node.create_subscription(String, '/repair_rmf/task_states', on_task, latched)
node.create_subscription(SystemStatus, '/control/status',
                         lambda m: seen.update(robot={r.robot_id: r for r in m.robots}.get('robot1')), 10)
summon = node.create_client(Summon, '/robot/summon')
estop = node.create_client(SetBool, '/control/estop')
params = node.create_client(SetParameters, '/robot1/fake_move_to_server/set_parameters')


def wait(cond, label, timeout=40):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
        value = cond()
        if value:
            return value
    raise TimeoutError(label)


def call(client, request):
    client.wait_for_service(timeout_sec=20)
    future = client.call_async(request)
    wait(future.done, client.srv_name)
    return future.result()


def at(x, y, location):
    r = seen['robot']
    return (seen['pose'] and math.dist(seen['pose'], (x, y)) < 0.2 and not seen['active']
            and r is not None and r.location == location and r.state != r.MOVING)


def go(location, x, y):
    res = call(summon, Summon.Request(robot_id='robot1', location=location))
    assert res.accepted, res.message
    wait(lambda: at(x, y, location), f'arrive {location}')
    print(f'PASS {backend} move {location}: pose={seen["pose"]} rmf={seen["tasks"]}', flush=True)


try:
    launch('pc_a', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1')
    if backend == 'rmf':
        launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py')
        wait(lambda: 'DIRECT_TASKS enabled' in (out / 'rmf.log').read_text(), 'RMF enrollment')
    executable = Path(get_package_prefix('repair_control')) / 'lib/repair_control/control_node'
    launch('control', str(executable), '--ros-args',
           '-p', f'move_backend:={backend}', '-p', 'robots:=robot1',
           '-p', 'rmf_waypoints:=charge_B:test_goal', '-p', f'db_path:={out}/control.db')
    wait(lambda: seen['pose'] and seen['robot'] and summon.service_is_ready(), 'control ready')
    time.sleep(3)

    go('charge_B', -12.5, -7.7)
    go('charge_A', -15.5, -7.7)

    call(params, SetParameters.Request(parameters=[Parameter('speed', value=0.3).to_parameter_msg()]))
    start = seen['pose']
    assert call(summon, Summon.Request(robot_id='robot1', location='charge_B')).accepted
    wait(lambda: math.dist(start, seen['pose']) > 0.2, 'moving')
    assert call(estop, SetBool.Request(data=True)).success
    wait(lambda: not seen['active'], 'goal terminal after estop')
    time.sleep(2)
    wait(lambda: True, 'spin')
    held = seen['pose']
    end = time.monotonic() + 3
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
        assert math.dist(held, seen['pose']) < 0.03 and not seen['active'], 'moved during estop'
    print(f'PASS {backend} estop: stopped at {held}', flush=True)
    assert call(estop, SetBool.Request(data=False)).success
    wait(lambda: at(-12.5, -7.7, 'charge_B'), 'resume after estop')
    print(f'PASS {backend} resume: pose={seen["pose"]} action_goals={len(seen["goals"])} rmf={seen["tasks"]}', flush=True)
    if backend == 'rmf':
        statuses = list(seen['tasks'].values())
        assert statuses.count('completed') == 3 and statuses.count('canceled') == 1, seen['tasks']
finally:
    for p in reversed(procs):
        if p.poll() is None:
            p.send_signal(signal.SIGINT)
    for p in procs:
        try:
            p.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait(timeout=10)
    node.destroy_node()
    rclpy.try_shutdown()

assert all(p.returncode == 0 for p in procs), [p.returncode for p in procs]
assert sum(path.read_text().count('process has finished cleanly')
           for path in out.glob('*.log')) == (5 if backend == 'rmf' else 2)
print(f'PASS {backend} shutdown', flush=True)
