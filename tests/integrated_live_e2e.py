#!/usr/bin/env python3
"""통합 스택 1회: 관제(rmf) + adapter(소유권 게이트 · lane) + 읽기 전용 Dashboard + Benchmark 내보내기.

컨테이너 안에서: integrated_live_e2e.py <결과 dir>   (scripts/verify_integrated.sh)
"""
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import rclpy
from ament_index_python.packages import get_package_share_directory
from repair_interfaces.srv import Summon

ROOT = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
assert os.environ.get('ROS_DOMAIN_ID') == '141'
config = Path(get_package_share_directory('repair_rmf')) / 'config'
procs = []


def launch(name, *cmd):
    log = (out / f'{name}.log').open('w')
    procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True))


def get(path):
    with urllib.request.urlopen(f'http://127.0.0.1:8155{path}', timeout=5) as response:
        return json.load(response)


rclpy.init()
node = rclpy.create_node('integrated_live_e2e')
summon = node.create_client(Summon, '/robot/summon')


def wait(cond, label, timeout=40):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
        try:
            value = cond()
        except OSError:
            value = None
        if value:
            return value
    raise TimeoutError(label)


def move(location, x):
    def accepted():                     # 도착 표시 직후에는 관제가 아직 '작업 중' 일 수 있다
        future = summon.call_async(Summon.Request(robot_id='robot1', location=location))
        wait(future.done, 'summon')
        if future.result().accepted:
            return True
        time.sleep(0.5)
    wait(accepted, f'summon {location}')

    def arrived():
        state = get('/api/state')
        robot = next(r for r in state['robots'] if r.get('name', r.get('key')) == 'robot1')
        return robot.get('pose') and abs(robot['pose']['x'] - x) < 0.2 and state
    return wait(arrived, f'dashboard shows {location}')


try:
    launch('pc_a', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1')
    launch('rmf', 'ros2', 'launch', 'repair_rmf', 'control_backend.launch.py', 'goal_timeout_sec:=60.0',
           f'ownership_db:={out}/control.db', f'zone_lanes_file:={config}/fake.zone_lanes.yaml')
    wait(lambda: 'DIRECT_TASKS enabled' in (out / 'rmf.log').read_text(), 'RMF enrollment')
    launch('control', 'ros2', 'run', 'repair_control', 'control_node', '--ros-args', '-p', 'move_backend:=rmf',
           '-p', 'robots:=robot1', '-p', 'rmf_waypoints:=charge_B:test_goal', '-p', f'db_path:={out}/control.db')
    wait(summon.service_is_ready, 'control ready')
    # 관측기는 외부 DDS profile 을 거부한다 (LOCALHOST 는 observer 가 직접 설정)
    launch('dashboard', 'env', '-u', 'FASTRTPS_DEFAULT_PROFILES_FILE', '-u', 'FASTDDS_DEFAULT_PROFILES_FILE', 'python3', '-u', str(ROOT / 'tools/visualization/serve.py'), '--mode', 'live-fake',
           '--domain', '141', '--backend', 'rmf', '--control-status', '--robots', 'robot1',
           '--graph', str(config / 'fake.graph.yaml'))
    wait(lambda: get('/api/state'), 'dashboard')
    time.sleep(3)
    move('charge_B', -12.5)
    state = move('charge_A', -15.5)
    (out / 'state.json').write_text(json.dumps(state, ensure_ascii=False, indent=1))
    assert get('/api/config')['mode'] == 'live-fake'
    tasks = json.dumps(state['task'] if 'task' in state else state.get('tasks'))
    assert 'repair-control-' in tasks, tasks
    print('PASS dashboard: live pose and RMF booking visible', flush=True)

    observer = ('repair_visualization_observer', '/')
    wait(lambda: observer[0] in node.get_node_names(), 'observer in graph')
    names = {name for name, _ in node.get_publisher_names_and_types_by_node(*observer)}
    clients = [name for name, _ in node.get_client_names_and_types_by_node(*observer)]
    assert names <= {'/parameter_events', '/rosout'} and not clients, (names, clients)
    print('PASS dashboard: observer has no command publisher, service or action client', flush=True)

    def released():                     # 도착 표시보다 관제의 정지 확인 · 원장 해제가 늦다
        con = sqlite3.connect(f'file:{out}/control.db?mode=ro', uri=True)
        try:
            return con.execute('SELECT COUNT(*) FROM rmf_requests WHERE released_at IS NOT NULL').fetchone()[0] == 2
        finally:
            con.close()
    wait(released, 'ledger released')
    subprocess.run([sys.executable, str(ROOT / 'tools/benchmark_bridge/export_control_db.py'), f'{out}/control.db',
                    '--out', f'{out}/events.jsonl', '--run-id', 'integrated-rmf', '--scenario', 'summon2',
                    '--backend', 'rmf', '--source-sha', os.environ.get('SOURCE_SHA', 'unknown')], check=True)
    events = [json.loads(line) for line in (out / 'events.jsonl').read_text().splitlines()]
    released = [e for e in events if e['event_type'] == 'rmf_released']
    assert len(released) == 2 and all(e['request_id'] and e['backend_task_id'] in tasks for e in released[-1:])
    subprocess.run([sys.executable, str(ROOT / 'tools/l3/benchmark/benchmark.py'), f'{out}/events.jsonl',
                    '--out', f'{out}/report'], check=True, capture_output=True)
    print('PASS benchmark: live ledger requests exported and accepted by the aggregator', flush=True)
finally:
    for proc in reversed(procs):
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGINT)
    for proc in procs:
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    node.destroy_node()
    rclpy.try_shutdown()
