#!/usr/bin/env python3
"""Exercise the controller and Jazzy Schedule with a CPU Fake through two crash boundaries."""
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
from action_msgs.msg import GoalStatus, GoalStatusArray
from ament_index_python.packages import get_package_prefix
from geometry_msgs.msg import PoseWithCovarianceStamped
from rcl_interfaces.srv import SetParameters
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.msg import SystemStatus
from repair_interfaces.srv import Summon
from rmf_task_msgs.msg import ApiRequest
from std_msgs.msg import String

backend = 'rmf'
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
assert os.environ.get('ROS_DOMAIN_ID') == '141'
assert os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE') == 'LOCALHOST'
procs = []


def launch(name, *cmd):
    log = (out / f'{name}.log').open('w')
    procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))


rclpy.init()
node = rclpy.create_node('control_backend_e2e')
seen = {'pose': None, 'robot': None, 'tasks': {}, 'active': False, 'goals': set(),
        'statuses': {}, 'zones': None, 'lane_ack': None}
latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)


def on_pose(m):
    seen['pose'] = (m.pose.pose.position.x, m.pose.pose.position.y)


def on_status(m):
    seen['active'] = any(s.status in (1, 2, 3) for s in m.status_list)
    for status in m.status_list:
        goal = bytes(status.goal_info.goal_id.uuid).hex()
        seen['goals'].add(goal)
        seen['statuses'][goal] = status.status


def on_task(m):
    d = json.loads(m.data)
    seen['tasks'][d['booking']['id']] = d.get('status')


node.create_subscription(PoseWithCovarianceStamped, '/robot1/amcl_pose', on_pose, 10)
node.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status', on_status, latched)
node.create_subscription(String, '/repair_rmf/task_states', on_task, latched)
node.create_subscription(String, '/repair_rmf/zone_locks',
                         lambda m: seen.update(zones=json.loads(m.data)), latched)
node.create_subscription(String, '/repair_rmf/lane_ack',
                         lambda m: seen.update(lane_ack=json.loads(m.data)), latched)
node.create_subscription(SystemStatus, '/control/status',
                         lambda m: seen.update(robot={r.robot_id: r for r in m.robots}.get('robot1')), 10)
summon = node.create_client(Summon, '/robot/summon')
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
    executable = Path(get_package_prefix('repair_control')) / 'lib/repair_control/control_node'
    launch(name, str(executable), '--ros-args',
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
    launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0',
           f'ownership_db:={out}/control.db')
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
    pose_at_crash = seen['pose']
    wait(lambda: seen['active'] and math.dist(pose_at_crash, seen['pose']) > 0.08,
         'Fake motion continues after controller crash')
    print('PASS restart: RMF task keeps running after control is killed', flush=True)

    second = control('control2')
    wait(lambda: seen['tasks'].get(row['booking_id']) == 'canceled' and not seen['active'], 'orphan canceled')
    wait(lambda: seen['robot'], 'control2 status')
    held = seen['pose']
    assert math.dist(held, (-12.5, -7.7)) > 0.5, held
    print(f'PASS restart: orphan task canceled by the new control, stopped at {held}', flush=True)
    assert 'RMF 미종결 요청' in (out / 'control2.log').read_text()
    wait(lambda: ledger()[0]['released_at'], 'confirmed stop released reservation')

    time.sleep(2)
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=1.0).to_parameter_msg()]))
    go('charge_A', -15.5, -7.7)
    rows = ledger()
    assert len(rows) == 2 and all(r['released_at'] for r in rows), rows
    assert rows[0]['final_status'] == 'stopped' and rows[1]['final_status'] == 'completed', rows
    print('PASS restart: released after stop confirmation, one new request completed', flush=True)

    # RMF core · Fleet · relay 와 관제가 함께 죽었다가 다시 뜸: 상태를 알 수 없으므로 재전송하지 않는다
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=0.15).to_parameter_msg()]))
    start = seen['pose']
    assert call(summon, Summon.Request(robot_id='robot1', location='charge_B')).accepted
    wait(lambda: math.dist(start, seen['pose']) > 0.2 and seen['active'], 'moving')
    before_restart = ledger()[-1]
    assert before_restart['booking_id'] and before_restart['released_at'] is None, before_restart
    active_goal, = (goal for goal, status in seen['statuses'].items() if status in (1, 2, 3))
    for proc in (second, procs[1]):
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
    seen.update(robot=None, tasks={}, zones=None, lane_ack=None)
    # Seed a persisted Fake equipment hold at the crash boundary. This synthetic
    # mapping exercises recovery and publication without commanding equipment.
    zone_map = out / 'zone_lanes.yaml'
    zone_map.write_text('forklift_area: [1]\n')
    with sqlite3.connect(out / 'control.db') as connection:
        connection.execute('INSERT INTO equipment_locks VALUES (?, ?, ?)',
                           ('forklift', 'forklift_area', time.time()))
    connection.close()
    launch('rmf2', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0',
           f'ownership_db:={out}/control.db', f'zone_lanes_file:={zone_map}')
    wait(lambda: 'DIRECT_TASKS enabled' in (out / 'rmf2.log').read_text(), 'RMF re-enrollment')
    third = control('control3')
    wait(lambda: seen['robot'] and seen['statuses'].get(active_goal) == GoalStatus.STATUS_CANCELED
         and not seen['active'],
         'orphan Action CANCELED')
    wait(lambda: seen['zones'] and seen['zones']['zones'] == {'forklift_area': 'forklift'}
         and seen['lane_ack'] == {'seq': seen['zones']['seq'], 'closed': [1]},
         'restored equipment lock applied to RMF lane')
    count = len(ledger())
    # Summon admission is synchronous. The runner can reject execution afterward.
    admission = call(summon, Summon.Request(robot_id='robot1', location='charge_B'))
    old_goals = set(seen['goals'])
    end, held = time.monotonic() + 22, seen['pose']
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
        assert not seen['active'] and math.dist(held, seen['pose']) < 0.03, 'moved while quarantined'
    rows = ledger()
    assert len(rows) == count and rows[-1]['released_at'] is None, rows[-1]
    assert rows[-1]['booking_id'] == before_restart['booking_id'] and seen['goals'] == old_goals
    assert 'NAVIGATE task=' not in (out / 'rmf2.log').read_text()
    assert before_restart['booking_id'] not in seen['tasks'], seen['tasks']
    (out / 'recovery_observation.json').write_text(json.dumps({
        'request': rows[-1], 'action_uuid': active_goal, 'action_status': seen['statuses'][active_goal],
        'pose': held, 'zone_locks': seen['zones'], 'lane_ack': seen['lane_ack'],
        'next_summon_admitted': admission.accepted, 'new_move_to_goals': 0,
        'rmf_booking_observed_after_restart': False,
    }, indent=2) + '\n')
    print(f'PASS RMF restart: booking held, Action {active_goal} canceled, '
          f'stationary pose={held}, lane_ack={seen["lane_ack"]}, no resend', flush=True)

    # 사람이 확인한 뒤의 해제 (HANDOFF 의 절차): 관제를 끄고 원장을 닫고 다시 켠다
    third.send_signal(signal.SIGINT)
    third.wait(timeout=20)
    con = sqlite3.connect(out / 'control.db')
    with con:
        con.execute("UPDATE rmf_requests SET phase='terminal', final_status='operator_cleared', "
                    "released_at=strftime('%s','now') WHERE released_at IS NULL AND request_id=?",
                    (rows[-1]['request_id'],))
        con.execute("DELETE FROM equipment_locks WHERE equipment_id=? AND zone=?",
                    ('forklift', 'forklift_area'))
    con.close()
    seen['robot'] = None
    fourth = control('control4')
    wait(lambda: seen['robot'], 'control4 status')
    wait(lambda: seen['zones'] and seen['zones']['zones'] == {}
         and seen['lane_ack'] == {'seq': seen['zones']['seq'], 'closed': []}, 'lane reopened')
    time.sleep(3)
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=1.0).to_parameter_msg()]))
    go('charge_B', -12.5, -7.7)
    print('PASS operator clear: moves again after the documented release', flush=True)

    # Isolate Adapter enforcement from the controller's earlier replay cancellation.
    fourth.send_signal(signal.SIGINT)
    fourth.wait(timeout=20)
    api = node.create_publisher(ApiRequest, '/task_api_requests', latched)
    wait(lambda: api.get_subscription_count() > 0, 'direct API subscriber')
    old_goals = set(seen['goals'])
    held = seen['pose']
    for request_id in (rows[1]['wire_request_id'], 'repair-control-foreign-1'):
        api.publish(ApiRequest(request_id=request_id, json_msg=json.dumps({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': 'robot1', 'request': {
                'category': 'compose', 'description': {'phases': [{'activity': {
                    'category': 'go_to_place', 'description': {'one_of': [{'waypoint': 'charge_A'}]}
                }}]}
            }
        })))
        wait(lambda: f'REFUSED task={request_id} ' in (out / 'rmf2.log').read_text(), 'adapter refused')
        wait(lambda: seen['tasks'].get(request_id) == 'canceled', 'unowned RMF task canceled')
        assert seen['goals'] == old_goals and not seen['active']
        assert math.dist(held, seen['pose']) < 0.03
    print('PASS ownership: released and foreign bookings canceled without a MoveTo', flush=True)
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
