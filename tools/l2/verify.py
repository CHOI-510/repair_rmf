"""Run two simultaneous direct tasks on disjoint graph edges."""
import argparse
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path

import rclpy
import uvicorn
from geometry_msgs.msg import PoseWithCovarianceStamped
from launch import LaunchDescription, LaunchService
from launch.actions import ExecuteProcess
from launch_ros.actions import Node

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tests'))
from poc1_e2e import Probe


def launch(uri):
    service = LaunchService(argv=[])
    service.include_launch_description(LaunchDescription([
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule'),
        *(Node(package='repair_navigation', executable='fake_move_to_server',
               namespace=robot) for robot in ('robot1', 'robot2')),
        ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'adapter.py'), uri]),
    ]))
    return service.run()


def verify(probe, logfile):
    goals = {'robot1': ('west_wait', (-15.5, -4.7)),
             'robot2': ('east_wait', (-12.5, -4.7))}
    poses = {}
    subscriptions = []

    def pose(robot, message):
        point = message.pose.pose.position
        poses[robot] = (point.x, point.y)

    for robot in goals:
        subscriptions.append(probe.node.create_subscription(
            PoseWithCovarianceStamped, f'/{robot}/amcl_pose',
            lambda msg, robot=robot: pose(robot, msg), 10,
        ))

    def ready():
        log = logfile.read_text()
        return all(robot in poses and robot in probe.fleet.get('robots', {})
                   and f'[l2_{robot}]: DIRECT_TASKS enabled' in log for robot in goals)

    probe.wait(ready, 'two fleet entries with independent pose and commission', timeout=45)
    starts = dict(poses)
    requests = {}
    requested = time.time()
    for robot, (waypoint, _) in goals.items():
        requests[robot] = probe.send({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': robot,
            'request': {'category': 'compose', 'description': {'category': 'go_to_place', 'phases': [
                {'activity': {'category': 'go_to_place',
                              'description': {'one_of': [{'waypoint': waypoint}]}}}
            ]}},
        })
    rows = []
    for robot, request in requests.items():
        reply = probe.wait(lambda: probe.responses.get(request), f'{robot} response')
        assert reply.get('success'), reply
        task = reply['state']['booking']['id']
        state = probe.wait(lambda: probe.terminal(task), f'{robot} terminal', timeout=45)
        assert state.get('assigned_to', {}).get('name') == robot, state
        assert state['status'] == 'completed', state
        assert math.dist(poses[robot], goals[robot][1]) <= 0.12, poses
        log = logfile.read_text()
        prefix = rf'\[l2_{robot}\]: '
        matches = re.findall(prefix + rf'GOAL_ACCEPTED task={re.escape(task)} uuid=([0-9a-f]{{32}})', log)
        assert len(matches) == 1, matches
        assert re.search(prefix + rf'ACTION_RESULT task={re.escape(task)} status=4 success=True', log)
        rows.append(dict(robot=robot, task_id=task, action_goal_uuid=matches[0],
                         terminal=state['status'], start=starts[robot], end=poses[robot],
                         displacement_m=math.dist(starts[robot], poses[robot])))
    assert len({row['task_id'] for row in rows}) == 2
    assert len({row['action_goal_uuid'] for row in rows}) == 2
    return dict(data_kind='actual', scenario_id='disjoint_edges', robot_count=2,
                graph_id='l2/config/graph.yaml', requested_unix_s=requested, robots=rows)


def stop_launch(process):
    if process.poll() is None:
        process.send_signal(signal.SIGINT)
    try:
        status = process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)
        raise
    assert status == 0, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('141', 'LOCALHOST'):
        parser.error('requires isolated domain 141 and LOCALHOST discovery')
    args.evidence.mkdir(parents=True, exist_ok=True)
    log = args.evidence / 'launch.log'
    rclpy.init()
    probe = Probe()
    with ExitStack() as cleanup:
        cleanup.callback(rclpy.try_shutdown)
        cleanup.callback(probe.node.destroy_node)
        listener = cleanup.enter_context(socket.socket())
        listener.bind(('127.0.0.1', 0))
        server = uvicorn.Server(uvicorn.Config(
            probe.receive, interface='asgi3', ws='wsproto', lifespan='off', log_level='warning'
        ))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()

        def stop_server():
            server.should_exit = True
            thread.join(5)

        cleanup.callback(stop_server)
        probe.wait(lambda: server.started, 'local task-state sink')
        uri = f'ws://127.0.0.1:{listener.getsockname()[1]}/_internal'
        with log.open('x') as stream:
            process = subprocess.Popen([sys.executable, '-u', __file__, '--launch', uri],
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                result = verify(probe, log)
            finally:
                stop_launch(process)
    assert log.read_text().count('process has finished cleanly') == 4, log
    (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS two disjoint direct tasks')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--launch']:
        raise SystemExit(launch(sys.argv[2]))
    main()
