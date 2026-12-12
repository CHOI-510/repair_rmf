"""Run two simultaneous direct tasks on disjoint graph edges."""
import argparse
import ast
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
from rosidl_runtime_py.convert import message_to_ordereddict
from rclpy.qos import QoSProfile
import uvicorn
from geometry_msgs.msg import PoseWithCovarianceStamped
from std_srvs.srv import SetBool
from rmf_traffic_msgs.msg import ItineraryClear, ItinerarySet, ItineraryDelay, NegotiationNotice, NegotiationConclusion, NegotiationProposal, NegotiationRejection, NegotiationAck, NegotiationForfeit
from launch import LaunchDescription, LaunchService
from launch.actions import ExecuteProcess
from launch_ros.actions import Node

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'tests'))
from poc1_e2e import Probe
from schedule_gate import initial_plan_separation, minimum_separation
from negotiation_trace import rounds


BIDIRECTIONAL_STARTS = {'robot1': [-6.0, -2.0, 0.0], 'robot2': [6.0, -2.0, math.pi]}


def launch(uri, timed, junction, negotiate, guard, replace, bidirectional):
    service = LaunchService(argv=[])
    service.include_launch_description(LaunchDescription([
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule'),
        *((ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'timed_fake.py'),
                                '--ros-args', '-r', f'__ns:=/{robot}',
                                *(['-p', f'initial_pose:={BIDIRECTIONAL_STARTS[robot]}']
                                  if bidirectional else [])]) if timed else
           Node(package='repair_navigation', executable='fake_move_to_server', namespace=robot))
          for robot in ('robot1', 'robot2')),
        ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'adapter.py'), uri, *(['--timed'] if timed else []), *(['--junction'] if junction else []), *(['--negotiate'] if negotiate else []), *(['--guard'] if guard else []), *(['--replace'] if replace else []), *(['--bidirectional'] if bidirectional else [])]),
    ]))
    return service.run()


def verify(probe, logfile, scenario, observations):
    goals = {'robot1': ('west_wait', (-15.5, -4.7)),
             'robot2': ('east_wait', (-12.5, -4.7))}
    poses = {}
    central_seen = False
    subscriptions = []
    negotiation_types = {
        'notice': NegotiationNotice, 'conclusion': NegotiationConclusion,
        'proposal': NegotiationProposal, 'rejection': NegotiationRejection,
        'ack': NegotiationAck, 'forfeit': NegotiationForfeit,
    }
    itinerary_types = {'set': ItinerarySet, 'delay': ItineraryDelay, 'clear': ItineraryClear}

    def record(message):
        data = json.loads(json.dumps(message_to_ordereddict(message), default=list))
        row = {'received_ns': time.time_ns(), 'type': type(message).__name__}
        if isinstance(message, tuple(itinerary_types.values())):
            row['data'] = data
            observations['itinerary'].append(row)
        else:
            row.update(data)
            observations['negotiation'].append(row)

    topic_types = {f'/rmf_traffic/negotiation_{key}': cls
                   for key, cls in negotiation_types.items()}
    topic_types.update({f'/rmf_traffic/itinerary_{key}': cls
                        for key, cls in itinerary_types.items()})
    for topic, cls in topic_types.items():
        subscriptions.append(probe.node.create_subscription(cls, topic, record, QoSProfile(depth=100)))

    def pose(robot, message):
        nonlocal central_seen
        point = message.pose.pose.position
        if robot == "robot1" and abs(point.x + 14) < 0.15 and abs(point.y + 4.7) < 0.12:
            central_seen = True
        poses[robot] = (point.x, point.y)
        stamp = message.header.stamp
        observations['pose'][robot].append([stamp.sec * 10**9 + stamp.nanosec, point.x, point.y])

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
    participant_re = r'Registered participant \[(\d+)\] named \[(robot[12])\] owned by \[repair\]'
    participants = {name: int(pid) for pid, name in re.findall(participant_re, logfile.read_text())}
    assert participants.keys() == goals.keys() and len(set(participants.values())) == 2
    if scenario in {'crossing', 'guarded-bottleneck'}:
        goals = {'robot1': ('east_wait', (-12.5, -4.7)),
                 'robot2': ('west_wait', (-15.5, -4.7))}
    if scenario == 'junction':
        goals = {'robot1': ('northeast', (-12.5, -1.7)),
                 'robot2': ('northwest', (-15.5, -1.7))}
    if scenario == 'bidirectional':
        goals = {'robot1': ('r1_goal', (6.0, 2.0)), 'robot2': ('r2_goal', (-6.0, 2.0))}
    if scenario.startswith('lane-'):
        goals = {'robot1': ('east_wait', (-12.5, -4.7))}
        client = probe.node.create_client(SetBool, '/l2/test_central_closure')
        for closed in (True, False) if scenario == 'lane-reopen' else (True,):
            assert client.wait_for_service(timeout_sec=5)
            future = client.call_async(SetBool.Request(data=closed))
            probe.wait(future.done, 'lane update response')
            assert future.result().success
            until = time.monotonic() + 1
            while time.monotonic() < until:
                rclpy.spin_once(probe.node, timeout_sec=0.05)
    observations['traffic_topics'] = {
        topic: f'rmf_traffic_msgs/msg/{cls.__name__}' for topic, cls in topic_types.items()
    }
    observations['publisher_qos'] = {
        topic: [dict(reliability=endpoint.qos_profile.reliability.name,
                     durability=endpoint.qos_profile.durability.name,
                     depth=endpoint.qos_profile.depth)
                for endpoint in probe.node.get_publishers_info_by_topic(topic)]
        for topic in observations['traffic_topics']
    }
    starts = dict(poses)
    if scenario == 'negotiation':
        client = probe.node.create_client(SetBool, '/l2/inject_schedule_conflict')
        assert client.wait_for_service(timeout_sec=5)
        expected = set(participants.values())
        future = client.call_async(SetBool.Request(data=False))
        probe.wait(future.done, 'conflict injection acknowledgment')
        assert future.result().success, future.result().message
        notice = probe.wait(lambda: next((row for row in observations['negotiation']
                                          if set(row.get('participants', [])) == expected), None),
                            'real RMF conflict notice')
        conclusion = probe.wait(lambda: next((row for row in observations['negotiation']
                                              if row['type'] == 'NegotiationConclusion'
                                              and row['conflict_version'] == notice['conflict_version']), None),
                                'matching RMF negotiation conclusion', timeout=20)
        until = time.monotonic() + 0.5
        while time.monotonic() < until:
            rclpy.spin_once(probe.node, timeout_sec=0.05)
            assert all(math.dist(starts[robot], poses[robot]) < 0.02 for robot in poses)
        assert 'GOAL_ACCEPTED task=' not in logfile.read_text()
        return dict(data_kind='actual', scenario_id=scenario, participants=participants,
                    negotiation_resolved=conclusion['resolved'], robots=[])

    if scenario == 'negotiation-active':
        goals = {'robot2': ('west_wait', (-15.5, -4.7))}
    requests = {}
    requested = time.time()
    if scenario == 'bidirectional':
        client = probe.node.create_client(SetBool, '/l2/test_bidirectional_pair')
        assert client.wait_for_service(timeout_sec=5)
        future = client.call_async(SetBool.Request(data=True))
        probe.wait(future.done, 'paired direct task submission')
        assert future.result().success, future.result().message
    for robot, (waypoint, _) in goals.items():
        if scenario == 'bidirectional':
            requests[robot] = f'bidirectional-{robot}'
            continue
        requests[robot] = probe.send({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': robot,
            'request': {'category': 'compose', 'description': {'category': 'go_to_place', 'phases': [
                {'activity': {'category': 'go_to_place',
                              'description': {'one_of': [{'waypoint': waypoint}]}}}
            ]}},
        })
    if scenario == 'negotiation-active':
        probe.wait(lambda: '[l2_robot2]: GOAL_ACCEPTED task=' in logfile.read_text(),
                   'active MoveTo before conflict')
        client = probe.node.create_client(SetBool, '/l2/inject_schedule_conflict')
        assert client.wait_for_service(timeout_sec=5)
        future = client.call_async(SetBool.Request(data=True))
        probe.wait(future.done, 'active conflict injection acknowledgment')
        assert future.result().success, future.result().message
        expected = set(participants.values())
        notice = probe.wait(lambda: next((row for row in observations['negotiation']
                                          if set(row.get('participants', [])) == expected), None),
                            'active conflict Notice')
        conclusion = probe.wait(lambda: next((row for row in observations['negotiation']
                                              if row['type'] == 'NegotiationConclusion'
                                              and row['conflict_version'] == notice['conflict_version']), None),
                                'active conflict Conclusion', timeout=20)
        observations['active_conflict_resolved'] = conclusion['resolved']
        if conclusion['resolved']:
            probe.wait(lambda: poses['robot2'][0] < -15.3 and poses['robot2'][1] > -2.0,
                       'robot2 traversed the north bypass', timeout=35)
            # robot1 is physically idle and cannot report checkpoints on its
            # deliberately synthetic route. Withdraw it only after the bypass.
            clear = probe.node.create_client(SetBool, '/l2/clear_virtual_route')
            assert clear.wait_for_service(timeout_sec=5)
            response = clear.call_async(SetBool.Request(data=True))
            probe.wait(response.done, 'virtual itinerary withdrawal')
            assert response.result().success, response.result().message
            observations['virtual_route_withdrawn'] = True
    if scenario in {'cancel', 'offline', 'plan-replaced'}:
        reply = probe.wait(lambda: probe.responses.get(requests['robot1']), 'robot1 acceptance')
        task = reply['state']['booking']['id']
        probe.wait(lambda: math.dist(poses['robot1'], starts['robot1']) > 0.2, 'robot1 moving')
        if scenario == 'plan-replaced':
            client = probe.node.create_client(SetBool, '/l2/replace_active_plan')
            assert client.wait_for_service(timeout_sec=5)
            future = client.call_async(SetBool.Request(data=True))
            probe.wait(future.done, 'replacement acknowledgment')
            assert future.result().success, future.result().message
            probe.wait(lambda: 'TIMED_INVALIDATED plan=' in logfile.read_text(),
                       'TimedFake stopped the old plan')
        elif scenario == 'cancel':
            request = probe.send({'type': 'cancel_task_request', 'task_id': task})
            assert probe.wait(lambda: probe.responses.get(request), 'cancel ack')['success']
        else:
            match = re.search(r'\[fake_move_to_server-2\]: process started with pid \[(\d+)\]', logfile.read_text())
            assert match, 'robot1 Fake process not found'
            pid = int(match[1])
            os.kill(pid, signal.SIGSTOP)
            try:
                probe.wait(lambda: '[l2_robot1]: POSE_STATUS offline' in logfile.read_text(), 'offline')
                probe.wait(lambda: probe.terminal(task), 'offline task terminal')
            finally:
                os.kill(pid, signal.SIGCONT)
    cleanup_tasks = set()
    if scenario == 'guarded-bottleneck':
        rejected = probe.wait(lambda: re.search(
            r'\[l2_(robot[12])\]: BOTTLENECK_REJECT', logfile.read_text()),
            'bottleneck refuses uncleared segment', timeout=40).group(1)
        for robot, request in requests.items():
            reply = probe.wait(lambda: probe.responses.get(request), f'{robot} response')
            task = reply['state']['booking']['id']
            if robot == rejected:
                probe.wait(lambda: probe.terminal(task), 'guard-rejected task terminal')
            elif not probe.terminal(task):
                cancel = probe.send({'type': 'cancel_task_request', 'task_id': task})
                ack = probe.wait(lambda: probe.responses.get(cancel), 'peer cleanup cancellation')
                if ack.get('success'):
                    cleanup_tasks.add(task)
    rows = []
    for robot, request in requests.items():
        if scenario == 'bidirectional':
            probe.wait(lambda: f'PAIR_RESPONSE {robot} success=True' in logfile.read_text(),
                       f'{robot} direct task acceptance')
            task = request
        else:
            reply = probe.wait(lambda: probe.responses.get(request), f'{robot} response')
            assert reply.get('success'), reply
            task = reply['state']['booking']['id']
        state = probe.wait(lambda: probe.terminal(task), f'{robot} terminal', timeout=45)
        assert state.get('assigned_to', {}).get('name') == robot, state
        interrupted = robot == 'robot1' and scenario in {'cancel', 'offline', 'plan-replaced'}
        guarded = scenario == 'guarded-bottleneck' and state['status'] == 'canceled'
        assert state['status'] == ('canceled' if interrupted or guarded else 'completed'), state
        if not (interrupted or guarded):
            assert math.dist(poses[robot], goals[robot][1]) <= 0.12, poses
        log = logfile.read_text()
        prefix = rf'\[l2_{robot}\]: '
        matches = re.findall(prefix + rf'GOAL_ACCEPTED task={re.escape(task)} uuid=([0-9a-f]{{32}})', log)
        if guarded:
            reason = 'fixture_cleanup' if task in cleanup_tasks else 'clearance_rejected'
            if reason == 'clearance_rejected':
                assert f"[l2_{robot}]: BOTTLENECK_REJECT" in log
            rows.append(dict(robot=robot, task_id=task, terminal='canceled',
                             action_goal_uuids=matches, reason=reason))
            continue
        assert matches and (scenario != "disjoint" or len(matches) == 1), matches
        action_result = ('6 success=False' if scenario == 'plan-replaced' else '5 success=False') if interrupted else '4 success=True'
        probe.wait(lambda: re.search(
            prefix + rf'ACTION_RESULT task={re.escape(task)} status={action_result}',
            logfile.read_text()), f'{robot} Action terminal')
        if interrupted:
            settled = poses[robot]
            until = time.monotonic() + 0.5
            while time.monotonic() < until:
                rclpy.spin_once(probe.node, timeout_sec=0.05)
                assert math.dist(poses[robot], settled) < 0.025
        rows.append(dict(robot=robot, task_id=task, action_goal_uuid=matches[0], action_goal_uuids=matches,
                         terminal=state['status'], start=starts[robot], end=poses[robot],
                         displacement_m=math.dist(starts[robot], poses[robot])))
    assert len({row['task_id'] for row in rows}) == len(rows)
    all_goals = [goal for row in rows for goal in row['action_goal_uuids']]
    assert len(set(all_goals)) == len(all_goals)
    log = logfile.read_text()
    waypoints = [int(i) for i in re.findall(r'\[l2_robot1\]: RMF_WAYPOINT index=(\d+)', log)]
    if scenario == 'disjoint':
        assert log.rfind('GOAL_ACCEPTED task=') < log.find('ACTION_RESULT task='), 'actions did not overlap'
    if scenario == 'lane-closed':
        assert {4, 5}.issubset(waypoints) and 6 not in waypoints, waypoints
    if scenario == 'lane-reopen':
        assert central_seen and not {4, 5}.intersection(waypoints), waypoints
    return dict(data_kind='actual', scenario_id=scenario, robot_count=2,
                graph_id='l2/config/' + {'junction': 'junction.yaml', 'bidirectional': 'bidirectional.yaml'}.get(scenario, 'graph.yaml'), requested_unix_s=requested,
                participants=participants, robot1_waypoints=waypoints, robots=rows)


def traffic_waits(log):
    """Native RMF traffic dependency waits, on the same clock as pose stamps."""
    pattern = r'\[INFO\] \[(\d+\.\d+)\] \[l2_fleet_adapter\]: \[repair/(robot[12])\] (done )?waiting for traffic'
    started = {}
    waits = []
    for stamp, robot, done in re.findall(pattern, log):
        if done and robot in started:
            waits.append(dict(robot=robot, start_s=started.pop(robot), end_s=float(stamp)))
        elif not done:
            started.setdefault(robot, float(stamp))
    return waits


def verify_bidirectional(result, observations, log):
    participants = set(result['participants'].values())
    agreement = next((entry for entry in observations['negotiation_rounds']
                      if entry.get('resolved') and set(entry.get('participants', [])) == participants
                      and {item['participant'] for item in entry['selected_table']} == participants
                      and {item['for_participant'] for item in entry['proposals']} == participants
                      and {ack['participant'] for ack in entry['acks']
                           if ack['updating'] and ack['matched_plan_id'] is not None} == participants), None)
    assert agreement is not None, observations['negotiation_rounds']
    initial = observations['initial_plan_min_separation_m']
    assert initial is not None and initial < 1.34, initial
    assert observations['min_sampled_separation_m'] >= 1.34
    for row in result['robots']:
        robot = row['robot']
        participant = result['participants'][robot]
        ack = next(item for item in agreement['acks'] if item['participant'] == participant)
        prefix = rf'\[l2_{robot}\]: '
        task = re.escape(row['task_id'])
        events = re.findall(prefix + rf'(APPROVED_MOVE|GOAL_ACCEPTED|ACTION_RESULT|MOVE_COMPLETE) task={task}(.*)', log)
        expected = ['APPROVED_MOVE', 'GOAL_ACCEPTED', 'ACTION_RESULT', 'MOVE_COMPLETE']
        assert [event for event, _ in events] == expected * len(row['action_goal_uuids']), events
        moves = []
        for index in range(0, len(events), 4):
            (_, approved), (_, accepted), (_, terminal), (_, pose) = events[index:index + 4]
            match = re.fullmatch(r' plan=(\d+) set=(\d+) target=(.*)', approved)
            assert match and int(match[1]) == ack['matched_plan_id']
            assert int(match[2]) == ack['itinerary_version']
            assert terminal == ' status=4 success=True', terminal
            moves.append(dict(plan=int(match[1]), itinerary_version=int(match[2]),
                              target=ast.literal_eval(match[3]), uuid=accepted.removeprefix(' uuid='),
                              terminal_status=4, completed_pose=ast.literal_eval(pose.removeprefix(' pose='))))
        row['moves'] = moves
    visited = {tuple(move['target']) for row in result['robots'] for move in row['moves']}
    assert {(0.0, 0.0), (0.0, 2.8)} <= visited, visited
    result.update(verdict='PASS', agreement=agreement, clean_process_exits=4,
                  min_sampled_separation_m=observations['min_sampled_separation_m'],
                  initial_plan_min_separation_m=initial)
    print(f'PASS bidirectional agreement, approved Actions, pose and both RMF tasks; '
          f'{result["min_sampled_separation_m"]:.3f} m')


def stop_launch(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGINT)
    try:
        status = process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)
        raise
    assert status == 0, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario', choices=['bidirectional', 'negotiation', 'negotiation-active', 'plan-replaced', 'guarded-bottleneck', 'disjoint', 'crossing', 'junction', 'lane-closed', 'lane-reopen', 'cancel', 'offline'], default='disjoint')
    parser.add_argument('--timed', action='store_true', help='follow RMF itinerary departure times')
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if args.scenario in {'bidirectional', 'guarded-bottleneck', 'plan-replaced'} and not args.timed:
        parser.error(f'{args.scenario} requires --timed')
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('152', 'LOCALHOST'):
        parser.error('requires isolated domain 152 and LOCALHOST discovery')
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
            process = subprocess.Popen([sys.executable, '-u', __file__, '--launch', uri, *(['--timed'] if args.timed else []),
                                        *(['--junction'] if args.scenario == 'junction' else []),
                                        *(['--negotiate'] if args.scenario in {'negotiation', 'negotiation-active'} else []),
                                        *(['--guard'] if args.scenario == 'guarded-bottleneck' else []),
                                        *(['--bidirectional'] if args.scenario == 'bidirectional' else []),
                                        *(['--replace'] if args.scenario == 'plan-replaced' else [])],
                                       cwd=args.evidence,
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            observations = {'negotiation': [], 'itinerary': [], 'pose': {'robot1': [], 'robot2': []}}
            try:
                result = verify(probe, log, args.scenario, observations)
            finally:
                observations['negotiation_rounds'] = rounds(
                    observations['negotiation'], observations['itinerary'])
                observations['rmf_traffic_waits'] = traffic_waits(log.read_text())
                first, second = observations['pose'].values()
                observations['min_sampled_separation_m'] = minimum_separation(first, second)
                observations["initial_plan_min_separation_m"] = initial_plan_separation(observations["itinerary"])
                (args.evidence / 'observations.json').write_text(json.dumps(observations, indent=2) + '\n')
                stop_launch(process)
    assert log.read_text().count('process has finished cleanly') == 4, log
    if args.scenario != 'bidirectional':
        (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    if args.scenario == 'bidirectional':
        verify_bidirectional(result, observations, log.read_text())
        (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    elif args.scenario == 'guarded-bottleneck':
        minimum = observations['min_sampled_separation_m']
        assert minimum is not None and minimum >= 1.34, minimum
        assert any(row.get('reason') == 'clearance_rejected' for row in result['robots']), result
        print(f'PASS guarded bottleneck rejection, minimum center separation {minimum:.3f} m')
    elif args.scenario in {'crossing', 'junction'}:
        separation = observations.get('min_sampled_separation_m')
        print(f'PASS {args.scenario} task and Action completion')
        if separation is not None and separation < 2 * 0.67:
            raise SystemExit(f'FAIL crossing Fake footprint clearance: {separation:.3f} m')
        if args.timed and separation is not None and observations['rmf_traffic_waits']:
            print(f'PASS sampled itinerary-paced wait/resume and clearance: {separation:.3f} m')
        else:
            print('UNVERIFIED planned wait/resume and clearance')
    elif args.scenario == 'negotiation-active':
        active = result['participants']['robot2']
        idle = result['participants']['robot1']
        accepted = next((entry for entry in observations['negotiation_rounds']
                         if entry.get('resolved') and any(
                             ack['participant'] == active and ack['matched_plan_id'] is not None
                             for ack in entry['acks']) and any(
                             ack['participant'] == idle and not ack['updating']
                             for ack in entry['acks'])), None)
        assert accepted is not None, observations['negotiation_rounds']
        assert any(y > -2.0 for _, _, y in observations['pose']['robot2']), 'bypass not executed'
        assert observations['min_sampled_separation_m'] >= 1.34
        assert 'REPLAN_RESUME task=' in log.read_text(), 'replacement handoff not exercised'
        print('PASS active agreement, itinerary revision, and executed bypass')
    elif args.scenario == 'negotiation':
        first = observations['negotiation_rounds'][0]
        expected = set(result['participants'].values())
        assert first['resolved'] is False and not first['selected_table']
        assert {item['for_participant'] for item in first['proposals']} == expected
        assert {item['rejected_by'] for item in first['rejections']} == expected
        assert {item['participant'] for item in first['acks'] if not item['updating']} == expected
        print(f'PASS explicit RMF negotiation observed; resolved={result["negotiation_resolved"]}')
    else:
        print(f'PASS {args.scenario}')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--launch']:
        raise SystemExit(launch(sys.argv[2], "--timed" in sys.argv[3:], "--junction" in sys.argv[3:], "--negotiate" in sys.argv[3:], "--guard" in sys.argv[3:], "--replace" in sys.argv[3:], "--bidirectional" in sys.argv[3:]))
    main()
