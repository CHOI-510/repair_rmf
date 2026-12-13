"""Verify two direct tasks through the production Adapter and RMF Schedule."""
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
from rosgraph_msgs.msg import Clock
from tf2_msgs.msg import TFMessage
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
                    'moving-cancel', 'moving-offline', 'moving-reject', 'moving-clock-pause',
                    'moving-schedule-restart', 'moving-path-deviation'}
PAIR_SCENARIOS = MOVING_SCENARIOS | {'bidirectional'}


def publish_clock(node, pause, done):
    publisher = node.create_publisher(Clock, '/clock', 10)
    stamp = 120_000_000_000
    previous = time.monotonic_ns()
    while not done.wait(0.02):
        now = time.monotonic_ns()
        if not pause.is_set():
            stamp += now - previous
        previous = now
        message = Clock()
        message.clock.sec, message.clock.nanosec = divmod(stamp, 10**9)
        publisher.publish(message)


def launch(uri, moving_variant, sim_tf, command_v1=False, v8_ledger=False):
    service = LaunchService(argv=[])
    service.include_launch_description(LaunchDescription([
        Node(package='rmf_traffic_ros2', executable='rmf_traffic_schedule',
             parameters=[{'use_sim_time': sim_tf}],
             respawn=moving_variant == 'moving-schedule-restart', respawn_delay=0.5),
        *(ExecuteProcess(cmd=[sys.executable, '-u',
                              str(HERE / ('contracts/command_fake.py' if command_v1 else 'timed_fake.py')),
                              '--ros-args', '-r', f'__ns:=/{robot}',
                              '-p', f'initial_pose:={BIDIRECTIONAL_STARTS[robot]}',
                              *(['-p', 'use_sim_time:=true', '-p', 'publish_tf_pose:=true'] if sim_tf else []),
                              *(['-p', 'require_new_plan_on_cancel:=true'] if moving_variant else []),
                              *(['-p', 'cancel_terminal_delay:=2.5']
                                if moving_variant == 'moving-terminal-hold' and robot == 'robot2' else [])])
          for robot in ('robot1', 'robot2')),
        ExecuteProcess(cmd=[sys.executable, '-u', str(HERE / 'fixture.py'), uri,
                            *(['--sim-tf'] if sim_tf else []),
                            *(['--command-v1'] if command_v1 else []),
                            *(['--v8-ledger'] if v8_ledger else []),
                            *(['--moving-replan', '--' + moving_variant] if moving_variant else [])]),
    ]))
    return service.run()


def verify(probe, logfile, scenario, observations, clock_pause=None):
    goals = {'robot1': (6.0, 2.0), 'robot2': (-6.0, 2.0)}
    poses = {}
    received_at = {}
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

    def pose(robot, point, stamp):
        poses[robot] = (point.x, point.y)
        received_at[robot] = time.monotonic()
        observations['pose'][robot].append([stamp.sec * 10**9 + stamp.nanosec, point.x, point.y])

    for robot in goals:
        if clock_pause is not None:
            subscriptions.append(probe.node.create_subscription(
                TFMessage, f'/{robot}/tf',
                lambda msg, robot=robot: pose(robot, msg.transforms[0].transform.translation,
                                             msg.transforms[0].header.stamp), 10))
        else:
            subscriptions.append(probe.node.create_subscription(
                PoseWithCovarianceStamped, f'/{robot}/amcl_pose',
                lambda msg, robot=robot: pose(robot, msg.pose.pose.position, msg.header.stamp), 10))

    def ready():
        log = logfile.read_text()
        return all(robot in poses and robot in probe.fleet.get('robots', {})
                   and f'[repair_rmf_bridge.{robot}]: DIRECT_TASKS enabled' in log for robot in goals)

    probe.wait(ready, 'two fleet entries with independent pose and commission', timeout=45)
    participant_re = r'Registered participant \[(\d+)\] named \[(robot[12])\] owned by \[repair\]'
    participants = {name: int(pid) for pid, name in re.findall(participant_re, logfile.read_text())}
    assert participants.keys() == goals.keys() and len(set(participants.values())) == 2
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
    requested = time.time()
    client = probe.node.create_client(SetBool, '/l2/test_bidirectional_pair')
    assert client.wait_for_service(timeout_sec=5)
    future = client.call_async(SetBool.Request(data=True))
    probe.wait(future.done, 'paired direct task submission')
    assert future.result().success, future.result().message
    if scenario in MOVING_SCENARIOS:
        client = probe.node.create_client(SetBool, '/l2/test_moving_conflict')
        assert client.wait_for_service(timeout_sec=5)
        def both_moving():
            for robot in goals:
                samples = observations['pose'][robot]
                if len(samples) < 2:
                    return False
                last, prior = samples[-1], samples[-2]
                if (time.monotonic() - received_at[robot] > 0.3 or math.dist(last[1:], prior[1:]) <= 0.02
                        or math.dist(poses[robot], starts[robot]) <= 0.3):
                    return False
            return True

        probe.wait(both_moving, 'both robots moving on their first active Actions', timeout=15)
        if scenario == 'moving-clock-pause':
            return verify_clock_pause(probe, logfile, poses, participants, clock_pause)
        if scenario == 'moving-schedule-restart':
            return verify_schedule_restart(probe, logfile, poses, participants)
        if scenario == 'moving-path-deviation':
            return verify_path_deviation(probe, logfile, participants)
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

    rows = []
    for robot in goals:
        probe.wait(lambda: f'PAIR_RESPONSE {robot} success=True' in logfile.read_text(),
                   f'{robot} direct task acceptance')
        task = f'bidirectional-{robot}'
        state = probe.wait(lambda: probe.terminal(task), f'{robot} terminal', timeout=65 if scenario in MOVING_SCENARIOS else 45)
        assert state.get('assigned_to', {}).get('name') == robot, state
        assert state['status'] == 'completed', state
        assert math.dist(poses[robot], goals[robot]) <= 0.12, poses
        log = logfile.read_text()
        prefix = rf'\[repair_rmf_bridge\.{robot}\]: '
        matches = re.findall(prefix + rf'GOAL_ACCEPTED task={re.escape(task)} uuid=([0-9a-f]{{32}})', log)
        assert matches
        probe.wait(lambda: re.search(
            prefix + rf'ACTION_RESULT task={re.escape(task)} status=4 success=True',
            logfile.read_text()), f'{robot} Action terminal')
        rows.append(dict(robot=robot, task_id=task, action_goal_uuid=matches[0], action_goal_uuids=matches,
                         terminal=state['status'], start=starts[robot], end=poses[robot],
                         displacement_m=math.dist(starts[robot], poses[robot])))
    assert len({row['task_id'] for row in rows}) == len(rows)
    all_goals = [goal for row in rows for goal in row['action_goal_uuids']]
    assert len(set(all_goals)) == len(all_goals)
    return dict(data_kind='actual', scenario_id=scenario, robot_count=2,
                graph_id='l2/config/bidirectional.yaml', requested_unix_s=requested,
                participants=participants, robots=rows)


def traffic_waits(log):
    """Native RMF traffic dependency waits measured using wall log stamps."""
    pattern = r'\[INFO\] \[(\d+\.\d+)\] \[repair_fleet_adapter\]: \[repair/(robot[12])\] (done )?waiting for traffic'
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
        plans = re.findall(rf'\[repair_rmf_bridge\.{robot}\]: APPROVED_MOVE task={task} plan=(\d+) set=(\d+)', log)
        assert len(plans) > move_index, plans
        plan, revision = plans[move_index]
        revisions.add((result['participants'][robot], int(plan), int(revision)))
    return revisions


def committed_revisions(entry):
    return {(ack['participant'], ack['matched_plan_id'], ack['itinerary_version'])
            for ack in entry['acks'] if ack['updating'] and ack['matched_plan_id'] is not None}



def conflict_separation(log, updates, participants, label):
    plans = {}
    for robot, participant in participants.items():
        injected = re.search(rf'\[repair_rmf_bridge\.{robot}\]: {label} plan=(\d+)', log)
        if injected:
            plans[participant] = int(injected[1])
    if plans:
        assert len(plans) == len(participants), plans
        updates = [row for row in updates if row['type'] == 'ItinerarySet'
                   and plans.get(row['data']['participant']) == row['data']['plan']]
    return initial_plan_separation(updates)


def verify_bidirectional(result, observations, log):
    participants = set(result['participants'].values())
    accepted = executed_revisions(result, log, 0)
    agreement = next((entry for entry in observations['negotiation_rounds']
                      if entry.get('resolved') and set(entry.get('participants', [])) == participants
                      and {item['participant'] for item in entry['selected_table']} == participants
                      and {item['for_participant'] for item in entry['proposals']} == participants
                      and committed_revisions(entry) == accepted), None)
    assert agreement is not None, observations['negotiation_rounds']
    initial = conflict_separation(log, observations['itinerary'], result['participants'],
                                  'INJECT_INITIAL_CONFLICT')
    assert initial is not None and initial < 1.34, initial
    assert observations['min_sampled_separation_m'] >= 1.34
    for row in result['robots']:
        robot = row['robot']
        participant = result['participants'][robot]
        ack = next(item for item in agreement['acks'] if item['participant'] == participant)
        prefix = rf'\[repair_rmf_bridge\.{robot}\]: '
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
    yielding = next(row for row in result['robots']
                    if any(move['target'] == (0.0, 2.8) for move in row['moves']))
    robot = yielding['robot']
    participant = result['participants'][robot]
    prefix = rf'\[(\d+\.\d+)\] \[repair_rmf_bridge\.{robot}\]: RMF_PLANNED_'
    wait = re.search(prefix + rf'WAIT participant={participant} plan=(\d+) until_ns=(\d+) ros_ns=(\d+)', log)
    assert wait, log
    resume = re.search(prefix + rf'RESUME participant={participant} plan={wait[2]} ros_ns=(\d+)', log)
    assert resume and int(resume[2]) >= int(wait[3]), resume
    samples = [sample for sample in observations['pose'][robot]
               if int(wait[4]) <= sample[0] <= int(resume[2])]
    assert len(samples) >= 3 and samples[-1][0] - samples[0][0] >= 200_000_000
    assert max(math.dist(sample[1:], yielding['start']) for sample in samples) <= 0.025
    yielding['planned_wait'] = dict(start_s=float(wait[1]), resumed_s=float(resume[1]),
                                   ros_wait_s=(int(resume[2]) - int(wait[4])) / 1e9,
                                   stationary_pose_samples=len(samples))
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
    old_terminal = r'\[(\d+\.\d+)\] \[repair_rmf_bridge\.(robot[12])\]: ACTION_RESULT task=bidirectional-robot[12] status=5'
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



def verify_path_deviation(probe, logfile, participants):
    robot = 'robot2'
    task = f'bidirectional-{robot}'
    client = probe.node.create_client(SetBool, f'/{robot}/qa_deviate_itinerary')
    assert client.wait_for_service(timeout_sec=3)
    future = client.call_async(SetBool.Request(data=True))
    probe.wait(future.done, 'force off-path Fake pose')
    assert future.result().success
    probe.wait(lambda: f'STOP reason=itinerary_path_deviation task={task}' in logfile.read_text(),
               'Adapter path deviation stop', timeout=5)
    probe.wait(lambda: f'ACTION_RESULT task={task} status=5' in logfile.read_text(),
               'deviating Action canceled')
    assert probe.wait(lambda: probe.terminal(task), 'deviating RMF task canceled')['status'] == 'canceled'
    assert logfile.read_text().count(f'GOAL_ACCEPTED task={task}') == 1
    cleanup_moving_tasks(probe, participants)
    return dict(data_kind='actual', scenario_id='moving-path-deviation', verdict='PASS',
                participants=participants, new_move_to_goals=0)


def verify_schedule_restart(probe, logfile, poses, participants):
    starts = r'\[rmf_traffic_schedule-1\]: process started with pid \[(\d+)\]'
    old = re.findall(starts, logfile.read_text())
    assert len(old) == 1
    os.kill(int(old[0]), signal.SIGKILL)
    probe.wait(lambda: len(re.findall(starts, logfile.read_text())) == 2, 'Schedule respawn')
    queries = r'Mirror handling new sync of [1-9]\d* queries from schedule node \[([^\]]+)\]'
    probe.wait(lambda: len(set(re.findall(queries, logfile.read_text()))) == 2, 'RMF mirror re-sync')
    for robot in participants:
        probe.wait(lambda: f'[repair_rmf_bridge.{robot}]: ACTION_RESULT task=bidirectional-{robot} status=5'
                   in logfile.read_text(), 'old Action canceled after Schedule restart', timeout=5)
        assert probe.wait(lambda: probe.terminal(f'bidirectional-{robot}'), 'task canceled')['status'] == 'canceled'
    probe.submit('r1_goal', accept=False)
    stopped = dict(poses)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        rclpy.spin_once(probe.node, timeout_sec=0.05)
        for robot in participants:
            assert math.dist(poses[robot], stopped[robot]) <= 0.025
            assert logfile.read_text().count(f'[repair_rmf_bridge.{robot}]: GOAL_ACCEPTED task=') == 1
    return dict(scenario_id='moving-schedule-restart', verdict='PASS', participants=participants,
                stopped_poses=stopped, new_direct_accepted=False,
                schedule_pids=re.findall(starts, logfile.read_text()))


def verify_clock_pause(probe, logfile, poses, participants, clock_pause):
    def event(robot, marker):
        return f'[repair_rmf_bridge.{robot}]: {marker}' in logfile.read_text()

    clock_pause.set()
    try:
        for robot in participants:
            probe.wait(lambda: event(robot, 'TF_POSE clock_stopped'), 'paused clock watchdog', timeout=5)
            probe.wait(lambda: event(robot, f'ACTION_RESULT task=bidirectional-{robot} status=5'),
                       'Action canceled during pause', timeout=5)
        stopped = dict(poses)
    finally:
        clock_pause.clear()
    for robot in participants:
        task = f'bidirectional-{robot}'
        assert probe.wait(lambda: probe.terminal(task), 'paused task terminal')['status'] == 'canceled'
        probe.wait(lambda: event(robot, 'POSE_STATUS restored'), 'TF restored after resume', timeout=5)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        rclpy.spin_once(probe.node, timeout_sec=0.05)
        for robot in participants:
            assert math.dist(poses[robot], stopped[robot]) <= 0.025
            assert logfile.read_text().count(f'[repair_rmf_bridge.{robot}]: GOAL_ACCEPTED task=') == 1
    return dict(scenario_id='moving-clock-pause', verdict='PASS', participants=participants,
                stopped_poses=stopped, guarded_robot_move_to_count=1)


def verify_moving_fault(probe, logfile, scenario, observations, participants, poses):
    robot = 'robot2'
    task = 'bidirectional-robot2'
    marker = '[repair_rmf_bridge.robot2]: '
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
    probe.wait(lambda: all(f'[repair_rmf_bridge.{name}]: ACTION_RESULT task=bidirectional-{name}' in logfile.read_text()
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
    injected_minimum = conflict_separation(log, observations['itinerary'], result['participants'],
                                           'INJECT_MOVING_CONFLICT')
    assert injected_minimum is not None and injected_minimum < threshold, injected_minimum
    for row in result['robots']:
        robot = row['robot']
        participant = result['participants'][robot]
        ack = next(item for item in agreement['acks'] if item['participant'] == participant)
        task = re.escape(row['task_id'])
        injected = re.search(rf'\[repair_rmf_bridge\.{robot}\]: INJECT_MOVING_CONFLICT plan=(\d+)', log)
        assert injected and int(injected[1]) != ack['matched_plan_id']
        events = re.findall(rf'\[(\d+\.\d+)\] \[repair_rmf_bridge\.{robot}\]: '
                            rf'(APPROVED_MOVE|GOAL_ACCEPTED|ACTION_RESULT|REPLAN_RESUME|MOVE_COMPLETE) task={task}(.*)', log)
        first = ['APPROVED_MOVE', 'GOAL_ACCEPTED', 'ACTION_RESULT', 'REPLAN_RESUME']
        completed = ['APPROVED_MOVE', 'GOAL_ACCEPTED', 'ACTION_RESULT', 'MOVE_COMPLETE']
        assert [kind for _, kind, _ in events] == first + completed * (len(row['action_goal_uuids']) - 1), events
        assert events[2][2] == ' status=5 success=False', events
        assert float(events[1][0]) < trigger['wall_ns'] / 1e9 < float(events[2][0])
        stable = re.search(r'pose_stamps=(\d+),(\d+) drift=(\S+) after_ros_ns=(\d+)', events[3][2])
        assert stable and int(stable[2]) - int(stable[1]) >= 200_000_000 and float(stable[3]) <= 0.025
        assert int(stable[1]) >= int(stable[4])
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
            held = re.search(rf'\[(\d+\.\d+)\] \[repair_rmf_bridge\.{key}\]: QA_ACK_HELD conflict={conflict} ', log)
            released = re.search(rf'\[(\d+\.\d+)\] \[repair_rmf_bridge\.{key}\]: QA_ACK_RELEASED conflict={conflict} ', log)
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
                  minimum_separation_m=minimum, separation_threshold_m=threshold,
                  conflicting_itinerary_minimum_m=injected_minimum)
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
    parser.add_argument('--scenario', choices=sorted(PAIR_SCENARIOS), default='bidirectional')
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--sim-tf', action='store_true')
    parser.add_argument('--command-v1', action='store_true')
    parser.add_argument('--v8-ledger', action='store_true')
    args = parser.parse_args()
    domain = '165' if args.sim_tf else '141'
    if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != (domain, 'LOCALHOST'):
        parser.error(f'requires isolated domain {domain} and LOCALHOST discovery')
    if args.scenario == 'moving-clock-pause' and not args.sim_tf:
        parser.error('moving-clock-pause requires --sim-tf')
    if args.command_v1 and not args.sim_tf:
        parser.error('--command-v1 requires --sim-tf')
    if args.scenario == 'moving-path-deviation' and not args.command_v1:
        parser.error('moving-path-deviation requires --command-v1')
    if args.v8_ledger and not args.command_v1:
        parser.error('--v8-ledger requires --command-v1')
    args.evidence.mkdir(parents=True, exist_ok=True)
    log = args.evidence / 'launch.log'
    rclpy.init()
    probe = Probe()
    with ExitStack() as cleanup:
        cleanup.callback(rclpy.try_shutdown)
        cleanup.callback(probe.node.destroy_node)
        clock_pause = None
        if args.sim_tf:
            clock_pause, clock_done = threading.Event(), threading.Event()
            clock_thread = threading.Thread(target=publish_clock, args=(probe.node, clock_pause, clock_done))
            clock_thread.start()
            cleanup.callback(clock_thread.join, 5)
            cleanup.callback(clock_done.set)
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
            process = subprocess.Popen([sys.executable, '-u', __file__, '--launch', uri,
                                        args.scenario, *(['--sim-tf'] if args.sim_tf else []),
                                        *(['--command-v1'] if args.command_v1 else []),
                                        *(['--v8-ledger'] if args.v8_ledger else [])],
                                       cwd=args.evidence,
                                       stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
            observations = {'negotiation': [], 'itinerary': [], 'pose': {'robot1': [], 'robot2': []}}
            try:
                result = verify(probe, log, args.scenario, observations, clock_pause)
                result['pose_clock'] = 'ros_sim' if args.sim_tf else 'system'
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
    if args.scenario == 'bidirectional':
        verify_bidirectional(result, observations, log.read_text())
    elif args.scenario in MOVING_SCENARIOS:
        result['run_id'] = args.evidence.name
        if args.scenario in {'moving-cancel', 'moving-offline', 'moving-reject',
                             'moving-clock-pause', 'moving-schedule-restart', 'moving-path-deviation'}:
            result.update(clean_process_exits=4,
                          minimum_separation_m=observations['min_sampled_separation_m'],
                          graph_sha256=hashlib.sha256((HERE / 'config/bidirectional.yaml').read_bytes()).hexdigest(),
                          negotiation_rounds=observations['negotiation_rounds'])
            if args.scenario == 'moving-reject':
                print('PASS moving rejection: both old Actions canceled and no replacement MoveTo')
            elif args.scenario == 'moving-schedule-restart':
                print('PASS Schedule restart: mirror re-synced, old Actions canceled, new Direct rejected')
            elif args.scenario == 'moving-clock-pause':
                print('PASS clock pause: both Actions canceled and no restart when clock resumed')
            else:
                print(f'PASS {args.scenario}: affected robot did not restart during the fault')
        else:
            verify_moving_replan(result, observations, log.read_text())
    (args.evidence / 'result.json').write_text(json.dumps(result, indent=2) + '\n')

if __name__ == '__main__':
    if sys.argv[1:2] == ['--launch']:
        scenario = sys.argv[3]
        raise SystemExit(launch(sys.argv[2], scenario if scenario in MOVING_SCENARIOS else None,
                                '--sim-tf' in sys.argv[4:], '--command-v1' in sys.argv[4:],
                                '--v8-ledger' in sys.argv[4:]))
    main()
