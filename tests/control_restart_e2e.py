#!/usr/bin/env python3
"""RMF 이동 중 관제를 SIGKILL 하고 다시 띄운다: 원장이 격리 → 취소 → 정지 확인 뒤에만 새 요청 (crash window)."""
import json
import math
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatusArray
from geometry_msgs.msg import PoseWithCovarianceStamped
from rcl_interfaces.srv import SetParameters
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.msg import SystemStatus
from repair_interfaces.srv import Summon
from std_msgs.msg import String
from std_srvs.srv import SetBool

backend = 'rmf'
out = Path(sys.argv[1])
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


def control(name):
    launch(name, 'ros2', 'run', 'repair_control', 'control_node', '--ros-args',
           '-p', 'move_backend:=rmf', '-p', 'robots:=robot1',
           '-p', 'rmf_waypoints:=charge_B:test_goal', '-p', f'db_path:={out}/control.db')
    wait(lambda: summon.service_is_ready(), f'{name} ready')
    return procs[-1]


def ledger():
    con = sqlite3.connect(f'file:{out}/control.db?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute('SELECT * FROM rmf_requests ORDER BY created_at')]
    finally:
        con.close()


try:
    launch('pc_a', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1')
    launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0')
    wait(lambda: 'DIRECT_TASKS enabled' in (out / 'rmf.log').read_text(), 'RMF enrollment')
    first = control('control1')
    wait(lambda: seen['pose'] and seen['robot'], 'control ready')
    time.sleep(3)
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=0.15).to_parameter_msg()]))
    start = seen['pose']
    assert call(summon, Summon.Request(robot_id='robot1', location='charge_B')).accepted
    wait(lambda: math.dist(start, seen['pose']) > 0.2 and seen['active'], 'moving')
    (row,) = ledger()
    assert row['released_at'] is None and row['booking_id'] == row['wire_request_id'], row

    os.killpg(first.pid, signal.SIGKILL)
    first.wait(timeout=10)
    seen['robot'] = None
    time.sleep(1)
    assert seen['active'] or seen['tasks'][row['booking_id']] == 'underway', 'task should outlive the control'
    print('PASS restart: RMF task keeps running after control is killed', flush=True)

    control('control2')
    wait(lambda: seen['tasks'].get(row['booking_id']) == 'canceled' and not seen['active'], 'orphan canceled')
    wait(lambda: seen['robot'], 'control2 status')
    held = seen['pose']
    assert math.dist(held, (-12.5, -7.7)) > 0.5, held
    print(f'PASS restart: orphan task canceled by the new control, stopped at {held}', flush=True)
    assert ledger()[0]['released_at'] is None
    assert 'RMF 미종결 요청' in (out / 'control2.log').read_text()

    time.sleep(2)
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=1.0).to_parameter_msg()]))
    go('charge_A', -15.5, -7.7)
    rows = ledger()
    assert len(rows) == 2 and all(r['released_at'] for r in rows), rows
    assert rows[0]['final_status'] == 'stopped' and rows[1]['final_status'] == 'completed', rows
    print('PASS restart: released after stop confirmation, one new request completed', flush=True)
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
