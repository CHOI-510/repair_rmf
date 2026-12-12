#!/usr/bin/env python3
"""Open-RMF L2 bidirectional bottleneck negotiation proof (CPU/Fake)."""
import csv
import json
import math
import queue
import sys
import time
from datetime import timedelta
from pathlib import Path

import numpy as np
import rclpy
import rmf_adapter
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.signals import SignalHandlerOptions
from rmf_traffic_msgs.msg import (
    ItinerarySet,
    NegotiationAck,
    NegotiationConclusion,
    NegotiationForfeit,
    NegotiationNotice,
    NegotiationProposal,
    NegotiationRejection,
    Participants,
)
from std_msgs.msg import String

EFC = rmf_adapter.easy_full_control
LEVEL = 'L1'
FOOTPRINT_M = 0.67
SAFE_MIN_DIST_M = 2.0 * FOOTPRINT_M  # 1.34 m

NEGOTIATION_QOS = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=1000,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.VOLATILE,
)
TRANSIENT_QOS = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=50,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.TRANSIENT_LOCAL,
)


class ProofObserver(Node):
    def __init__(self):
        super().__init__('l2_bidirectional_observer')
        self.t0 = time.monotonic()
        self.participants = {}
        self.itineraries = []
        self.negotiation_events = []
        self.task_states = {}
        self.task_history = []

        self.create_subscription(
            Participants, '/rmf_traffic/participants', self._on_participants, TRANSIENT_QOS
        )
        self.create_subscription(
            ItinerarySet, '/rmf_traffic/itinerary_set', self._on_itinerary, TRANSIENT_QOS
        )
        self.create_subscription(
            NegotiationNotice, '/rmf_traffic/negotiation_notice', self._on_notice, NEGOTIATION_QOS
        )
        self.create_subscription(
            NegotiationProposal,
            '/rmf_traffic/negotiation_proposal',
            self._on_proposal,
            NEGOTIATION_QOS,
        )
        self.create_subscription(
            NegotiationRejection,
            '/rmf_traffic/negotiation_rejection',
            self._on_rejection,
            NEGOTIATION_QOS,
        )
        self.create_subscription(
            NegotiationForfeit,
            '/rmf_traffic/negotiation_forfeit',
            self._on_forfeit,
            NEGOTIATION_QOS,
        )
        self.create_subscription(
            NegotiationAck, '/rmf_traffic/negotiation_ack', self._on_ack, NEGOTIATION_QOS
        )
        self.create_subscription(
            NegotiationConclusion,
            '/rmf_traffic/negotiation_conclusion',
            self._on_conclusion,
            NEGOTIATION_QOS,
        )
        self.create_subscription(String, '/task_state_update', self._on_task_state, TRANSIENT_QOS)

    def _now_rel(self):
        return round(time.monotonic() - self.t0, 4)

    def _on_participants(self, msg: Participants):
        for p in msg.participants:
            self.participants[int(p.id)] = {
                'id': int(p.id),
                'name': p.description.name,
                'owner': p.description.owner,
            }

    def _on_itinerary(self, msg: ItinerarySet):
        waypoints = [
            [
                [round(float(w.position[0]), 3), round(float(w.position[1]), 3), int(w.time)]
                for w in r.trajectory.waypoints
            ]
            for r in msg.itinerary
        ]
        deps = [
            [
                {
                    'on_participant': int(d.on_participant),
                    'on_plan': int(d.on_plan),
                    'on_route': int(d.on_route),
                    'on_checkpoint': int(d.on_checkpoint),
                }
                for d in r.dependencies
            ]
            for r in msg.itinerary
        ]
        self.itineraries.append(
            {
                't_rel_s': self._now_rel(),
                'participant': int(msg.participant),
                'plan': int(msg.plan),
                'itinerary_version': int(msg.itinerary_version),
                'waypoints': waypoints,
                'dependencies': deps,
            }
        )

    def _on_notice(self, msg: NegotiationNotice):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationNotice',
                'conflict_version': int(msg.conflict_version),
                'participants': [int(p) for p in msg.participants],
            }
        )

    def _on_proposal(self, msg: NegotiationProposal):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationProposal',
                'conflict_version': int(msg.conflict_version),
                'proposal_version': int(msg.proposal_version),
                'for_participant': int(msg.for_participant),
                'plan_id': int(msg.plan_id),
                'to_accommodate': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.to_accommodate
                ],
                'waypoints': [
                    [
                        [round(float(w.position[0]), 3), round(float(w.position[1]), 3)]
                        for w in r.trajectory.waypoints
                    ]
                    for r in msg.itinerary
                ],
            }
        )

    def _on_rejection(self, msg: NegotiationRejection):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationRejection',
                'conflict_version': int(msg.conflict_version),
                'rejected_by': int(msg.rejected_by),
                'table': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.table
                ],
                'alternatives': len(msg.alternatives),
            }
        )

    def _on_forfeit(self, msg: NegotiationForfeit):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationForfeit',
                'conflict_version': int(msg.conflict_version),
                'table': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.table
                ],
            }
        )

    def _on_ack(self, msg: NegotiationAck):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationAck',
                'conflict_version': int(msg.conflict_version),
                'acknowledgments': [
                    {
                        'participant': int(a.participant),
                        'updating': bool(a.updating),
                        'itinerary_version': int(a.itinerary_version),
                    }
                    for a in msg.acknowledgments
                ],
            }
        )

    def _on_conclusion(self, msg: NegotiationConclusion):
        self.negotiation_events.append(
            {
                't_rel_s': self._now_rel(),
                'type': 'NegotiationConclusion',
                'conflict_version': int(msg.conflict_version),
                'resolved': bool(msg.resolved),
                'table': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.table
                ],
            }
        )

    def _on_task_state(self, msg: String):
        try:
            payload = json.loads(msg.data)
            data = payload.get('data', payload)
            tid = data.get('booking', {}).get('id')
            status = data.get('status')
            if tid:
                self.task_states[tid] = status
                self.task_history.append(
                    {'t_rel_s': self._now_rel(), 'task_id': tid, 'status': status}
                )
        except Exception:
            pass


class FakeProofRobot:
    def __init__(self, name: str, initial_pose, config, fleet):
        self.name = name
        self.pose = list(initial_pose)
        self.inbox = queue.SimpleQueue()
        self.execution = None
        self.target = None
        self.waypoints_received = []
        self.callbacks = EFC.RobotCallbacks(
            lambda dest, ex: self.inbox.put(('navigate', dest, ex)),
            lambda act: self.inbox.put(('stop', act, None)),
            lambda cat, desc, ex: self.inbox.put(('action', cat, ex)),
        )
        state = EFC.RobotState(LEVEL, np.array(self.pose, dtype=float), 1.0)
        self.update_handle = fleet.add_robot(
            name, state, config.get_known_robot_configuration(name), self.callbacks
        )
        if self.update_handle is None:
            raise RuntimeError(f'Failed to enroll {name}')

    def ready(self):
        return self.update_handle.more() is not None

    def step(self, dt=0.05, speed=0.8):
        while not self.inbox.empty():
            kind, data, ex = self.inbox.get_nowait()
            if kind == 'navigate':
                self.execution = ex
                self.target = [float(v) for v in data.position]
                self.waypoints_received.append(
                    {'name': data.name, 'xy': [round(self.target[0], 3), round(self.target[1], 3)]}
                )
            elif kind == 'stop':
                if self.execution and self.execution.identifier.is_same(data):
                    self.execution = None
                    self.target = None

        if self.execution is not None and self.target is not None:
            if not self.execution.okay():
                self.execution = None
                self.target = None
            else:
                dx = self.target[0] - self.pose[0]
                dy = self.target[1] - self.pose[1]
                dist = math.hypot(dx, dy)
                step_dist = speed * dt
                if dist <= max(step_dist, 0.06):
                    self.pose[0], self.pose[1], self.pose[2] = self.target
                    ex = self.execution
                    self.execution = None
                    self.target = None
                    state = EFC.RobotState(LEVEL, np.array(self.pose, dtype=float), 1.0)
                    self.update_handle.update(state, ex.identifier)
                    ex.finished()
                    return
                self.pose[0] += step_dist * (dx / dist)
                self.pose[1] += step_dist * (dy / dist)
                self.pose[2] = math.atan2(dy, dx)

        state = EFC.RobotState(LEVEL, np.array(self.pose, dtype=float), 1.0)
        act_id = self.execution.identifier if self.execution is not None else None
        self.update_handle.update(state, act_id)


def compose_go_to_place(waypoint: str, start_ms: int):
    return {
        'category': 'compose',
        'description': {
            'category': 'go_to_place',
            'phases': [
                {
                    'activity': {
                        'category': 'go_to_place',
                        'description': {'one_of': [{'waypoint': waypoint}]},
                    }
                }
            ],
        },
        'unix_millis_earliest_start_time': start_ms,
    }


def run_trial(trial_idx: int, out_dir: Path):
    cfg_dir = Path(__file__).parent / 'config'
    observer = ProofObserver()
    executor = SingleThreadedExecutor()
    executor.add_node(observer)

    config = EFC.FleetConfiguration.from_config_files(
        str(cfg_dir / 'fleet.yaml'), str(cfg_dir / 'graph.yaml')
    )
    adapter = rmf_adapter.Adapter.make(
        f'l2_bidir_adapter_{trial_idx}', wait_time=timedelta(seconds=15)
    )
    if adapter is None:
        raise RuntimeError('RMF Traffic Schedule unavailable')
    adapter.start()
    fleet = adapter.add_easy_fleet(config)
    if fleet is None:
        raise RuntimeError('Failed to add easy fleet')

    r1 = FakeProofRobot('robot1', [-6.0, -2.0, 0.0], config, fleet)
    r2 = FakeProofRobot('robot2', [6.0, -2.0, math.pi], config, fleet)

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and not (r1.ready() and r2.ready()):
        executor.spin_once(timeout_sec=0.05)
    if not (r1.ready() and r2.ready()):
        raise RuntimeError('Robots failed to finish enrollment')

    for r in (r1, r2):
        c = r.update_handle.more().commission()
        c.accept_dispatched_tasks = False
        c.accept_direct_tasks = True
        c.perform_idle_behavior = False
        r.update_handle.more().set_commission(c)

    p1 = r1.update_handle.more().unstable_get_participant()
    p2 = r2.update_handle.more().unstable_get_participant()

    responses = {}
    start_ms = int(time.time() * 1000)
    t_submit = time.monotonic()
    r1.update_handle.more().submit_direct_request(
        compose_go_to_place('r1_goal', start_ms),
        f'bidir-t{trial_idx}-r1',
        lambda resp: responses.update({'robot1': resp}),
    )
    r2.update_handle.more().submit_direct_request(
        compose_go_to_place('r2_goal', start_ms),
        f'bidir-t{trial_idx}-r2',
        lambda resp: responses.update({'robot2': resp}),
    )

    pose_samples = []
    min_dist = math.inf
    end_deadline = time.monotonic() + 45.0
    r1_goal_xy = (6.0, 2.0)
    r2_goal_xy = (-6.0, 2.0)
    r1_arrived_t = None
    r2_arrived_t = None
    r1_seen_task = False
    r2_seen_task = False
    r1_rmf_done_t = None
    r2_rmf_done_t = None

    while time.monotonic() < end_deadline and rclpy.ok():
        executor.spin_once(timeout_sec=0.02)
        r1.step(dt=0.05)
        r2.step(dt=0.05)
        now_rel = round(time.monotonic() - observer.t0, 4)
        d = math.hypot(r1.pose[0] - r2.pose[0], r1.pose[1] - r2.pose[1])
        min_dist = min(min_dist, d)
        pose_samples.append(
            {
                't_rel_s': now_rel,
                'r1': [round(r1.pose[0], 3), round(r1.pose[1], 3)],
                'r2': [round(r2.pose[0], 3), round(r2.pose[1], 3)],
                'dist_m': round(d, 4),
            }
        )
        t1_cur = r1.update_handle.more().current_task_id()
        t2_cur = r2.update_handle.more().current_task_id()
        if t1_cur:
            r1_seen_task = True
        elif r1_seen_task and r1_rmf_done_t is None:
            r1_rmf_done_t = round(time.monotonic() - t_submit, 4)
        if t2_cur:
            r2_seen_task = True
        elif r2_seen_task and r2_rmf_done_t is None:
            r2_rmf_done_t = round(time.monotonic() - t_submit, 4)

        if r1_arrived_t is None and math.hypot(r1.pose[0] - r1_goal_xy[0], r1.pose[1] - r1_goal_xy[1]) <= 0.12 and r1.execution is None:
            r1_arrived_t = round(time.monotonic() - t_submit, 4)
        if r2_arrived_t is None and math.hypot(r2.pose[0] - r2_goal_xy[0], r2.pose[1] - r2_goal_xy[1]) <= 0.12 and r2.execution is None:
            r2_arrived_t = round(time.monotonic() - t_submit, 4)

        if (
            r1_arrived_t is not None
            and r2_arrived_t is not None
            and r1_rmf_done_t is not None
            and r2_rmf_done_t is not None
        ):
            break
        time.sleep(0.05)

    notices = [e for e in observer.negotiation_events if e['type'] == 'NegotiationNotice']
    conclusions = [e for e in observer.negotiation_events if e['type'] == 'NegotiationConclusion']
    acks = [e for e in observer.negotiation_events if e['type'] == 'NegotiationAck']
    proposals = [e for e in observer.negotiation_events if e['type'] == 'NegotiationProposal']
    rejections = [e for e in observer.negotiation_events if e['type'] == 'NegotiationRejection']

    p1_id, p2_id = int(p1.id), int(p2.id)
    itins_by_p = {
        p1_id: [it for it in observer.itineraries if it['participant'] == p1_id],
        p2_id: [it for it in observer.itineraries if it['participant'] == p2_id],
    }

    ack_participants = {
        a['participant']
        for ack in acks
        for a in ack['acknowledgments']
    }
    resolved_true = any(c['resolved'] for c in conclusions)
    both_acked = {p1_id, p2_id}.issubset(ack_participants)
    both_itins_updated = len(itins_by_p[p1_id]) >= 1 and len(itins_by_p[p2_id]) >= 1 and (
        len(itins_by_p[p1_id]) >= 2 or len(itins_by_p[p2_id]) >= 2
    )
    both_drives_done = (
        r1_arrived_t is not None
        and r2_arrived_t is not None
        and r1_rmf_done_t is not None
        and r2_rmf_done_t is not None
    )
    safe_distance = min_dist >= SAFE_MIN_DIST_M
    neg_duration_s = (
        round(conclusions[-1]['t_rel_s'] - notices[0]['t_rel_s'], 4)
        if notices and conclusions
        else None
    )

    passed = (
        len(notices) >= 1
        and resolved_true
        and both_acked
        and both_itins_updated
        and both_drives_done
        and safe_distance
    )

    summary = {
        'trial': trial_idx,
        'verdict': 'PASS' if passed else 'PARTIAL',
        'robot1_participant_id': p1_id,
        'robot2_participant_id': p2_id,
        'notices': len(notices),
        'proposals': len(proposals),
        'rejections': len(rejections),
        'acks': len(acks),
        'conclusions': len(conclusions),
        'resolved_true': resolved_true,
        'both_acked': both_acked,
        'negotiation_duration_s': neg_duration_s,
        'r1_itineraries': len(itins_by_p[p1_id]),
        'r2_itineraries': len(itins_by_p[p2_id]),
        'r1_arrived_s': r1_arrived_t,
        'r2_arrived_s': r2_arrived_t,
        'r1_rmf_done_s': r1_rmf_done_t,
        'r2_rmf_done_s': r2_rmf_done_t,
        'min_distance_m': round(min_dist, 4),
        'safe_min_dist_m': SAFE_MIN_DIST_M,
    }

    trial_artifact = {
        'summary': summary,
        'participants': observer.participants,
        'direct_responses': responses,
        'negotiation_events': observer.negotiation_events,
        'itineraries': observer.itineraries,
        'r1_waypoints': r1.waypoints_received,
        'r2_waypoints': r2.waypoints_received,
        'task_history': observer.task_history,
        'pose_samples_count': len(pose_samples),
    }
    (out_dir / f'trial_{trial_idx}.json').write_text(json.dumps(trial_artifact, indent=2))

    adapter.stop()
    observer.destroy_node()
    executor.shutdown()
    return summary


def main():
    trial_idx = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path('/tmp/l2_bidir_out')
    out_dir.mkdir(parents=True, exist_ok=True)

    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    try:
        summary = run_trial(trial_idx, out_dir)
    finally:
        rclpy.try_shutdown()

    csv_path = out_dir / 'results.csv'
    write_header = not csv_path.exists()
    with csv_path.open('a', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=list(summary.keys()))
        if write_header:
            writer.writeheader()
        writer.writerow(summary)

    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
