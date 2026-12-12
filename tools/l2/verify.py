"""Run two simultaneous direct tasks on disjoint graph edges."""
import argparse
import ast
import hashlib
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
import yaml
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

MOVING_SCENARIOS = {'moving-replan', 'moving-ack-delay', 'moving-terminal-hold', 'moving-lane-close',
                    'moving-cancel', 'moving-offline', 'moving-reject'}
PAIR_SCENARIOS = MOVING_SCENARIOS | {'bidirectional'}


def launch(uri, timed, junction, negotiate, guard, replace, bidirectional, moving_variant):
    service = LaunchService(argv=[])
    service.include_launch_description(LaunchDescription([
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule'),
        *((ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'timed_fake.py'),
                                '--ros-args', '-r', f'__ns:=/{robot}',
                                *(['-p', f'initial_pose:={BIDIRECTIONAL_STARTS[robot]}']
                                  if bidirectional else []),
                                *(['-p', 'require_new_plan_on_cancel:=true'] if moving_variant else []),
                                *(['-p', 'cancel_terminal_delay:=2.5']
                                  if moving_variant == 'moving-terminal-hold' and robot == 'robot2' else [])]) if timed else
           Node(package='repair_navigation', executable='fake_move_to_server', namespace=robot))
          for robot in ('robot1', 'robot2')),
        ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'adapter.py'), uri, *(['--timed'] if timed else []), *(['--junction'] if junction else []), *(['--negotiate'] if negotiate else []), *(['--guard'] if guard else []), *(['--replace'] if replace else []), *(['--bidirectional'] if bidirectional else []), *(['--moving-replan', '--' + moving_variant] if moving_variant else [])]),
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
    if scenario in PAIR_SCENARIOS:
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
    if scenario in PAIR_SCENARIOS:
        client = probe.node.create_client(SetBool, '/l2/test_bidirectional_pair')
        assert client.wait_for_service(timeout_sec=5)
        future = client.call_async(SetBool.Request(data=True))
        probe.wait(future.done, 'paired direct task submission')
        assert future.result().success, future.result().message
    for robot, (waypoint, _) in goals.items():
        if scenario in PAIR_SCENARIOS:
            requests[robot] = f'bidirectional-{robot}'
            continue
        requests[robot] = probe.send({
            'type': 'robot_task_request', 'fleet': 'repair', 'robot': robot,
            'request': {'category': 'compose', 'description': {'category': 'go_to_place', 'phases': [
                {'activity': {'category': 'go_to_place',
                              'description': {'one_of': [{'waypoint': waypoint}]}}}
            ]}},
        })
    if scenario in MOVING_SCENARIOS:
        client = probe.node.create_client(SetBool, '/l2/test_moving_conflict')
        assert client.wait_for_service(timeout_sec=5)
        def both_moving():
            for robot in goals:
                samples = observations['pose'][robot]
                if len(samples) < 2:
                    return False
                last, prior = samples[-1], samples[-2]
                if (time.time_ns() - last[0] > 300_000_000 or math.dist(last[1:], prior[1:]) <= 0.02
                        or math.dist(poses[robot], starts[robot]) <= 0.3):
                    return False
            return True

        probe.wait(both_moving, 'both robots moving on their first active Actions', timeout=15)
        events = observations['negotiation']
        previous = {row['conflict_version'] for row in events}
        observations['trigger'] = dict(wall_ns=time.time_ns(), poses=dict(poses),
                                       previous_conflicts=sorted(previous))
        future = client.call_async(SetBool.Request(data=True))
        probe.wait(future.done, 'moving conflict injection')
        assert future.result().success, future.result().message
        notice = probe.wait(lambda: next((row for row in events if row['type'] == 'NegotiationNotice'
                                and row['conflict_version'] not in previous), None),
                   'new NegotiationNotice after both robots moved', timeout=10)
        if scenario == 'moving-reject':
            return verify_moving_rejection(probe, logfile, observations, participants, poses, notice)
        if scenario in {'moving-cancel', 'moving-offline'}:
            return verify_moving_fault(probe, logfile, scenario, observations, participants, poses)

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
        if scenario in PAIR_SCENARIOS:
            probe.wait(lambda: f'PAIR_RESPONSE {robot} success=True' in logfile.read_text(),
                       f'{robot} direct task acceptance')
            task = request
        else:
            reply = probe.wait(lambda: probe.responses.get(request), f'{robot} response')
            assert reply.get('success'), reply
            task = reply['state']['booking']['id']
        state = probe.wait(lambda: probe.terminal(task), f'{robot} terminal', timeout=65 if scenario in MOVING_SCENARIOS else 45)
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
                graph_id='l2/config/' + ('bidirectional.yaml' if scenario in PAIR_SCENARIOS else
                                         'junction.yaml' if scenario == 'junction' else 'graph.yaml'), requested_unix_s=requested,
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


def executed_revisions(result, log, move_index):
    revisions = set()
    for row in result['robots']:
        robot = row['robot']
        task = re.escape(row['task_id'])
        plans = re.findall(rf'\[l2_{robot}\]: APPROVED_MOVE task={task} plan=(\d+) set=(\d+)', log)
        assert len(plans) > move_index, plans
        plan, revision = plans[move_index]
        revisions.add((result['participants'][robot], int(plan), int(revision)))
    return revisions


def committed_revisions(entry):
    return {(ack['participant'], ack['matched_plan_id'], ack['itinerary_version'])
            for ack in entry['acks'] if ack['updating'] and ack['matched_plan_id'] is not None}



def verify_bidirectional(result, observations, log):
    participants = set(result['participants'].values())
    accepted = executed_revisions(result, log, 0)
    agreement = next((entry for entry in observations['negotiation_rounds']
                      if entry.get('resolved') and set(entry.get('participants', [])) == participants
                      and {item['participant'] for item in entry['selected_table']} == participants
                      and {item['for_participant'] for item in entry['proposals']} == participants
                      and committed_revisions(entry) == accepted), None)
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


def cleanup_moving_tasks(probe, participants):
    for name in participants:
        task_id = f'bidirectional-{name}'
        if not probe.terminal(task_id):
            request = probe.send({'type': 'cancel_task_request', 'task_id': task_id})
            probe.wait(lambda: probe.responses.get(request), f'{name} cleanup cancellation acknowledgment')
            probe.wait(lambda: probe.terminal(task_id), f'{name} cleanup task terminal')
    until = time.monotonic() + 0.6
    while time.monotonic() < until:
        rclpy.spin_once(probe.node, timeout_sec=0.05)


def verify_moving_rejection(probe, logfile, observations, participants, poses, notice):
    conflict = notice['conflict_version']
    conclusion = probe.wait(lambda: next((event for event in observations['negotiation']
                            if event['type'] == 'NegotiationConclusion'
                            and event['conflict_version'] == conflict), None),
                           'unresolved active-pair conflict')
    assert not conclusion['resolved'] and not conclusion['table'], conclusion
    proposal_rejections = {event['rejected_by'] for event in observations['negotiation']
                           if event['type'] == 'NegotiationRejection' and event['conflict_version'] == conflict}
    assert proposal_rejections and proposal_rejections <= set(participants.values()), proposal_rejections
    old_terminal = r'\[(\d+\.\d+)\] \[l2_(robot[12])\]: ACTION_RESULT task=bidirectional-robot[12] status=5'
    probe.wait(lambda: len(re.findall(old_terminal, logfile.read_text())) == 2, 'both old Actions canceled')
    settled = dict(poses)
    until = time.monotonic() + 1.0
    while time.monotonic() < until:
        rclpy.spin_once(probe.node, timeout_sec=0.05)
        assert all(math.dist(settled[name], poses[name]) <= 0.025 for name in participants)
        assert logfile.read_text().count('GOAL_ACCEPTED task=') == 2
    cleanup_moving_tasks(probe, participants)
    assert logfile.read_text().count('GOAL_ACCEPTED task=') == 2
    return dict(data_kind='actual', scenario_id='moving-reject', participants=participants,
                trigger=observations['trigger'], notice=notice, conclusion=conclusion,
                rejected_by=sorted(proposal_rejections), stopped_poses=settled, move_to_count=2,
                old_action_terminal_s={name: stamp for stamp, name in re.findall(old_terminal, logfile.read_text())},
                cleanup_terminals={name: probe.terminal(f'bidirectional-{name}')['status'] for name in participants},
                verdict='PASS')



def verify_moving_fault(probe, logfile, scenario, observations, participants, poses):
    robot = 'robot2'
    task = 'bidirectional-robot2'
    marker = '[l2_robot2]: '
    before = logfile.read_text()
    assert before.count(marker + 'GOAL_ACCEPTED task=') == 1
    pid = None
    if scenario == 'moving-offline':
        match = re.search(r'\[python3-3\]: process started with pid \[(\d+)\]', before)
        assert match, 'robot2 Fake process not found'
        pid = int(match[1])
        os.kill(pid, signal.SIGSTOP)
    else:
        request = probe.send({'type': 'cancel_task_request', 'task_id': task})
        assert probe.wait(lambda: probe.responses.get(request), 'moving cancel acknowledgment')['success']
    try:
        if pid is not None:
            probe.wait(lambda: marker + 'POSE_STATUS offline' in logfile.read_text(), 'moving peer offline')
        if pid is None:
            assert probe.wait(lambda: probe.terminal(task), 'canceled task terminal')['status'] == 'canceled'
        settled = poses[robot]
        until = time.monotonic() + 1.0
        while time.monotonic() < until:
            rclpy.spin_once(probe.node, timeout_sec=0.05)
            assert math.dist(settled, poses[robot]) <= 0.025
            assert logfile.read_text().count(marker + 'GOAL_ACCEPTED task=') == 1
    finally:
        if pid is not None:
            os.kill(pid, signal.SIGCONT)
    observed_status = {name: probe.tasks.get(f'bidirectional-{name}', {}).get('status')
                       for name in participants}
    cleanup_moving_tasks(probe, participants)
    probe.wait(lambda: all(f'[l2_{name}]: ACTION_RESULT task=bidirectional-{name}' in logfile.read_text()
                           for name in participants), 'both original Action terminals')
    trigger = observations['trigger']
    return dict(data_kind='actual', scenario_id=scenario, participants=participants, trigger=trigger,
                guarded_robot=robot, guarded_robot_move_to_count=1, stopped_pose=settled,
                status_at_fault_end=observed_status,
                fault_observed=True, verdict='PASS',
                robot_terminals={name: probe.tasks.get(f'bidirectional-{name}', {}).get('status')
                                 for name in participants})



def verify_moving_replan(result, observations, log):
    pair = set(result['participants'].values())
    trigger = observations['trigger']
    accepted = executed_revisions(result, log, 1)
    agreement = next((entry for entry in observations['negotiation_rounds']
                      if entry['conflict_version'] not in trigger['previous_conflicts']
                      and entry.get('resolved')
                      and set(entry.get('participants', [])) == pair
                      and committed_revisions(entry) == accepted),
                     None)
    assert agreement is not None, observations['negotiation_rounds']
    profile = yaml.safe_load((HERE / 'config/bidirectional_fleet.yaml').read_text())['rmf_fleet']['profile']
    threshold = profile['footprint'] + max(profile['footprint'], profile['vicinity'])
    minimum = observations['min_sampled_separation_m']
    assert minimum is not None and minimum >= threshold, (minimum, threshold)
    for row in result['robots']:
        robot = row['robot']
        participant = result['participants'][robot]
        ack = next(item for item in agreement['acks'] if item['participant'] == participant)
        task = re.escape(row['task_id'])
        injected = re.search(rf'\[l2_{robot}\]: INJECT_MOVING_CONFLICT plan=(\d+)', log)
        assert injected and int(injected[1]) != ack['matched_plan_id']
        events = re.findall(rf'\[(\d+\.\d+)\] \[l2_{robot}\]: '
                            rf'(APPROVED_MOVE|GOAL_ACCEPTED|ACTION_RESULT|REPLAN_RESUME|MOVE_COMPLETE) task={task}(.*)', log)
        first = ['APPROVED_MOVE', 'GOAL_ACCEPTED', 'ACTION_RESULT', 'REPLAN_RESUME']
        completed = ['APPROVED_MOVE', 'GOAL_ACCEPTED', 'ACTION_RESULT', 'MOVE_COMPLETE']
        assert [kind for _, kind, _ in events] == first + completed * (len(row['action_goal_uuids']) - 1), events
        assert events[2][2] == ' status=5 success=False', events
        assert float(events[1][0]) < trigger['wall_ns'] / 1e9 < float(events[2][0])
        stable = re.search(r'pose_stamps=(\d+),(\d+) drift=(\S+)', events[3][2])
        assert stable and int(stable[2]) - int(stable[1]) >= 200_000_000 and float(stable[3]) <= 0.025
        assert int(stable[1]) > float(events[2][0]) * 1e9
        moves = []
        for i in range(4, len(events), 4):
            dispatched, accepted, terminal, pose = events[i:i + 4]
            plan = re.fullmatch(r' plan=(\d+) set=(\d+) target=(.*)', dispatched[2])
            assert plan and int(plan[1]) == ack['matched_plan_id'] and int(plan[2]) == ack['itinerary_version'], events
            assert terminal[2] == ' status=4 success=True'
            moves.append(dict(dispatched_s=dispatched[0], efc_plan_id=int(plan[1]),
                              itinerary_revision=int(plan[2]), uuid=accepted[2].removeprefix(' uuid='),
                              terminal_s=terminal[0], target=ast.literal_eval(plan[3]), completed_pose=ast.literal_eval(pose[2].removeprefix(' pose='))))
        assert moves
        row.update(injected_plan_id=int(injected[1]), previous_action_accepted_s=events[1][0], previous_action_terminal_s=events[2][0],
                   previous_action_terminal_status=5, pose_stabilized_s=events[3][0],
                   stabilization_pose_stamps_ns=[int(stable[1]), int(stable[2])],
                   stabilization_drift_m=float(stable[3]), move_to_count=len(row['action_goal_uuids']),
                   replacement_moves=moves)
    if result['scenario_id'] == 'moving-ack-delay':
        for row in result['robots']:
            key = re.escape(row['robot'])
            conflict = agreement['conflict_version']
            held = re.search(rf'\[(\d+\.\d+)\] \[l2_{key}\]: QA_ACK_HELD conflict={conflict} ', log)
            released = re.search(rf'\[(\d+\.\d+)\] \[l2_{key}\]: QA_ACK_RELEASED conflict={conflict} ', log)
            assert held and released and float(released[1]) - float(held[1]) >= 0.5
            assert float(row['replacement_moves'][0]['dispatched_s']) >= float(released[1])
            row.update(ack_held_s=held[1], ack_released_s=released[1])
    if result['scenario_id'] == 'moving-terminal-hold':
        held = re.search(r'\[(\d+\.\d+)\] \[robot2.fake_move_to_server\]: QA_CANCEL_TERMINAL_HELD', log)
        row = next(row for row in result['robots'] if row['robot'] == 'robot2')
        assert held and float(row['previous_action_terminal_s']) - float(held[1]) >= 2.4
        row['terminal_held_s'] = held[1]
    if result['scenario_id'] == 'moving-lane-close':
        assert 'QA_LANE_CLOSED lanes=4,5,6,7' in log
        for row in result['robots']:
            targets = {tuple(move['target']) for move in row['replacement_moves']}
            assert (0.0, 2.8) in targets and (0.0, 0.0) not in targets, targets
    signals = [event for event in observations['negotiation']
               if event['conflict_version'] == agreement['conflict_version']
               and event['type'] in {'NegotiationNotice', 'NegotiationAck', 'NegotiationConclusion'}]
    assert {event['type'] for event in signals} == {
        'NegotiationNotice', 'NegotiationAck', 'NegotiationConclusion'
    }
    result.update(verdict='PASS', clean_process_exits=4, trigger=trigger, agreement=agreement,
                  negotiation_signals=signals,
                  graph_sha256=hashlib.sha256((HERE / 'config/bidirectional.yaml').read_bytes()).hexdigest(),
                  minimum_separation_m=minimum, separation_threshold_m=threshold)
    print(f'PASS moving replan, both Action handoffs, both tasks completed; {minimum:.3f} m')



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
    parser.add_argument('--scenario', choices=[*sorted(MOVING_SCENARIOS), 'bidirectional', 'negotiation', 'negotiation-active', 'plan-replaced', 'guarded-bottleneck', 'disjoint', 'crossing', 'junction', 'lane-closed', 'lane-reopen', 'cancel', 'offline'], default='disjoint')
    parser.add_argument('--timed', action='store_true', help='follow RMF itinerary departure times')
    parser.add_argument('--evidence', type=Path, required=True)
    args = parser.parse_args()
    if args.scenario in PAIR_SCENARIOS | {'guarded-bottleneck', 'plan-replaced'} and not args.timed:
        parser.error(f'{args.scenario} requires --timed')
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) not in {('152', 'LOCALHOST'), ('158', 'LOCALHOST')}:
        parser.error('requires isolated domain 152 or 158 and LOCALHOST discovery')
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
                                        *(['--bidirectional'] if args.scenario in PAIR_SCENARIOS else []),
                                        *([args.scenario] if args.scenario in MOVING_SCENARIOS else []),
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
                try:
                    stop_launch(process)
                finally:
                    observations['clean_process_exits'] = log.read_text().count('process has finished cleanly')
                    (args.evidence / 'observations.json').write_text(json.dumps(observations, indent=2) + '\n')
    assert log.read_text().count('process has finished cleanly') == 4, log
    if args.scenario not in PAIR_SCENARIOS:
        (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    if args.scenario == 'bidirectional':
        verify_bidirectional(result, observations, log.read_text())
        (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    elif args.scenario in MOVING_SCENARIOS:
        result['run_id'] = args.evidence.name
        if args.scenario in {'moving-cancel', 'moving-offline', 'moving-reject'}:
            result.update(clean_process_exits=4,
                          minimum_separation_m=observations['min_sampled_separation_m'],
                          graph_sha256=hashlib.sha256((HERE / 'config/bidirectional.yaml').read_bytes()).hexdigest(),
                          negotiation_rounds=observations['negotiation_rounds'])
            if args.scenario == 'moving-reject':
                print('PASS moving rejection: both old Actions canceled and no replacement MoveTo')
            else:
                print(f'PASS {args.scenario}: affected robot did not restart during the fault')
        else:
            verify_moving_replan(result, observations, log.read_text())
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
        raise SystemExit(launch(sys.argv[2], "--timed" in sys.argv[3:], "--junction" in sys.argv[3:], "--negotiate" in sys.argv[3:], "--guard" in sys.argv[3:], "--replace" in sys.argv[3:], "--bidirectional" in sys.argv[3:], next((arg for arg in sys.argv[3:] if arg in MOVING_SCENARIOS), None)))
    main()
