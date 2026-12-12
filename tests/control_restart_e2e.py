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
from ament_index_python.packages import get_package_share_directory
from repair_interfaces.srv import EquipmentCommand, Summon
from rmf_task_msgs.msg import ApiRequest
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


zones_arg = 'zone_lanes_file:=' + str(Path(get_package_share_directory('repair_rmf')) / 'config/fake.zone_lanes.yaml')

try:
    launch('pc_a', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1')
    launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0',
           f'ownership_db:={out}/control.db', zones_arg)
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

    second = control('control2')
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

    # 원장 밖에서 끝난 id 재전송 · 처음 보는 id → adapter 가 MoveTo 전에 거절한다
    old = ledger()[-2]
    assert old['destination'] == 'charge_B' and old['released_at'], old
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=1.0).to_parameter_msg()]))
    api = node.create_publisher(ApiRequest, '/task_api_requests', latched)
    wait(lambda: api.get_subscription_count() > 0, 'api subscriber')
    wire = old['wire_request_id']
    goals = (out / 'rmf.log').read_text().count('NAVIGATE task=')
    for request_id in (wire, 'repair-control-foreign-1'):
        api.publish(ApiRequest(request_id=request_id, json_msg=json.dumps({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': 'robot1', 'request': {
                'category': 'compose', 'labels': [f'l3-idem-{request_id}'], 'description': {
                    'category': 'go_to_place', 'phases': [{'activity': {
                        'category': 'go_to_place', 'description': {'one_of': [{'waypoint': 'test_goal'}]}}}]}}})))
        wait(lambda: f'REFUSED task={request_id}' in (out / 'rmf.log').read_text(), 'refused')
        wait(lambda: seen['tasks'].get(request_id) == 'canceled' and not seen['active'], 'refused task canceled')
    assert (out / 'rmf.log').read_text().count('NAVIGATE task=') == goals
    assert math.dist(seen['pose'], (-15.5, -7.7)) < 0.2, seen['pose']
    count = len(ledger())
    go('charge_B', -12.5, -7.7)
    assert len(ledger()) == count + 1
    print('PASS ownership: replayed and foreign requests refused before MoveTo', flush=True)

    # 장비 구역 잠금 → lane close → 해제 → open
    acks = []
    node.create_subscription(String, '/repair_rmf/lane_ack', lambda m: acks.append(json.loads(m.data)['closed']), latched)
    launch('equipment', 'ros2', 'launch', 'repair_equipment', 'fake_equipment.launch.py')
    forklift = node.create_client(EquipmentCommand, '/equipment/command')
    wait(lambda: call(forklift, EquipmentCommand.Request(
        equipment_id='forklift', operation='goto', target='tire_rack')).accepted, 'forklift command')
    wait(lambda: [0, 1] in acks and acks[-1] == [], 'lanes closed then opened')
    print('PASS lanes: equipment zone lock closed RMF lanes, release opened them', flush=True)

    # lane 이 닫혀 있으면 RMF 는 로봇을 보내지 않고, 열리면 보낸다 (계획 입력 확인)
    zones = node.create_publisher(String, '/repair_rmf/zone_locks', latched)
    wait(lambda: zones.get_subscription_count() > 0, 'zone subscriber')
    zones.publish(String(data=json.dumps({'seq': 1, 'zones': {'test_block': 'test'}})))
    wait(lambda: acks[-1] == [0, 1], 'blocked')
    held = seen['pose']
    assert call(summon, Summon.Request(robot_id='robot1', location='charge_A')).accepted
    end = time.monotonic() + 5
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
        assert math.dist(held, seen['pose']) < 0.03, 'moved through a closed lane'
    zones.publish(String(data=json.dumps({'seq': 2, 'zones': {}})))
    wait(lambda: at(-15.5, -7.7, 'charge_A'), 'arrive after reopen')
    go('charge_B', -12.5, -7.7)
    print('PASS lanes: closed lane held the robot, reopen let the same request finish', flush=True)

    # RMF core · Fleet · relay 와 관제가 함께 죽었다가 다시 뜸: 상태를 알 수 없으므로 재전송하지 않는다
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=0.15).to_parameter_msg()]))
    start = seen['pose']
    assert call(summon, Summon.Request(robot_id='robot1', location='charge_A')).accepted
    wait(lambda: math.dist(start, seen['pose']) > 0.2 and seen['active'], 'moving')
    for proc in (second, procs[1]):
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
    seen['robot'], seen['tasks'] = None, {}
    launch('rmf2', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0',
           f'ownership_db:={out}/control.db')
    wait(lambda: 'DIRECT_TASKS enabled' in (out / 'rmf2.log').read_text(), 'RMF re-enrollment')
    third = control('control3')
    wait(lambda: seen['robot'] and not seen['active'], 'orphan goal canceled')
    count = len(ledger())
    call(summon, Summon.Request(robot_id='robot1', location='charge_B'))
    end, held = time.monotonic() + 22, seen['pose']
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
        assert not seen['active'] and math.dist(held, seen['pose']) < 0.03, 'moved while quarantined'
    rows = ledger()
    assert len(rows) == count and rows[-1]['released_at'] is None, rows[-1]
    print('PASS rmf restart: unknown booking held, nothing resent', flush=True)

    # 사람이 확인한 뒤의 해제 (HANDOFF 의 절차): 관제를 끄고 원장을 닫고 다시 켠다
    os.killpg(third.pid, signal.SIGINT)
    third.wait(timeout=20)
    con = sqlite3.connect(out / 'control.db')
    with con:
        con.execute("UPDATE rmf_requests SET phase='terminal', final_status='operator_cleared', "
                    "released_at=strftime('%s','now') WHERE released_at IS NULL AND request_id=?",
                    (rows[-1]['request_id'],))
    con.close()
    seen['robot'] = None
    control('control4')
    wait(lambda: seen['robot'], 'control4 status')
    time.sleep(3)
    call(params, SetParameters.Request(parameters=[Parameter('speed', value=1.0).to_parameter_msg()]))
    go('charge_B', -12.5, -7.7)
    print('PASS operator clear: moves again after the documented release', flush=True)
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
