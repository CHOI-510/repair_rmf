#!/usr/bin/env python3
"""Minimal deterministic Open-RMF Jazzy (2.7.2) Traffic Negotiation reproducer."""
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
import rmf_adapter.schedule as rmf_schedule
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
    NegotiationStates,
    NegotiationStatuses,
)

EFC = rmf_adapter.easy_full_control
LEVEL = 'L1'

NEGOTIATION_QOS = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=1000,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.VOLATILE,
)

STATE_QOS = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=1,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.TRANSIENT_LOCAL,
)

ITINERARY_QOS = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=10,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.VOLATILE,
)


class NegotiationObserver(Node):
    def __init__(self):
        super().__init__('negotiation_repro_observer')
        self.events = {
            'itinerary_set': [],
            'negotiation_notice': [],
            'negotiation_proposal': [],
            'negotiation_rejection': [],
            'negotiation_forfeit': [],
            'negotiation_ack': [],
            'negotiation_conclusion': [],
            'negotiation_states': [],
            'negotiation_statuses': [],
        }
        self.create_subscription(
            ItinerarySet, '/rmf_traffic/itinerary_set', self._on_itinerary, ITINERARY_QOS
        )
        self.create_subscription(
            NegotiationNotice,
            '/rmf_traffic/negotiation_notice',
            self._on_notice,
            NEGOTIATION_QOS,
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
            NegotiationAck,
            '/rmf_traffic/negotiation_ack',
            self._on_ack,
            NEGOTIATION_QOS,
        )
        self.create_subscription(
            NegotiationConclusion,
            '/rmf_traffic/negotiation_conclusion',
            self._on_conclusion,
            NEGOTIATION_QOS,
        )
        self.create_subscription(
            NegotiationStates,
            '/rmf_traffic/negotiation_states',
            self._on_states,
            STATE_QOS,
        )
        self.create_subscription(
            NegotiationStatuses,
            '/rmf_traffic/negotiation_statuses',
            self._on_statuses,
            STATE_QOS,
        )

    def _on_itinerary(self, msg: ItinerarySet):
        self.events['itinerary_set'].append(
            {
                't_wall': time.monotonic(),
                'participant': int(msg.participant),
                'plan': int(msg.plan),
                'version': int(msg.itinerary_version),
                'routes': len(msg.itinerary),
                'deps': [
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
                ],
                'waypoints': [
                    [
                        [float(w.position[0]), float(w.position[1]), int(w.time)]
                        for w in r.trajectory.waypoints
                    ]
                    for r in msg.itinerary
                ],
            }
        )

    def _on_notice(self, msg: NegotiationNotice):
        self.events['negotiation_notice'].append(
            {
                't_wall': time.monotonic(),
                'conflict_version': int(msg.conflict_version),
                'participants': [int(p) for p in msg.participants],
            }
        )

    def _on_proposal(self, msg: NegotiationProposal):
        self.events['negotiation_proposal'].append(
            {
                't_wall': time.monotonic(),
                'conflict_version': int(msg.conflict_version),
                'proposal_version': int(msg.proposal_version),
                'for_participant': int(msg.for_participant),
                'plan_id': int(msg.plan_id),
                'to_accommodate': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.to_accommodate
                ],
                'routes': len(msg.itinerary),
            }
        )

    def _on_rejection(self, msg: NegotiationRejection):
        self.events['negotiation_rejection'].append(
            {
                't_wall': time.monotonic(),
                'conflict_version': int(msg.conflict_version),
                'rejected_by': int(msg.rejected_by),
                'alternatives': len(msg.alternatives),
            }
        )

    def _on_forfeit(self, msg: NegotiationForfeit):
        self.events['negotiation_forfeit'].append(
            {
                't_wall': time.monotonic(),
                'conflict_version': int(msg.conflict_version),
                'table': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.table
                ],
            }
        )

    def _on_ack(self, msg: NegotiationAck):
        self.events['negotiation_ack'].append(
            {
                't_wall': time.monotonic(),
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
        self.events['negotiation_conclusion'].append(
            {
                't_wall': time.monotonic(),
                'conflict_version': int(msg.conflict_version),
                'resolved': bool(msg.resolved),
                'table': [
                    {'participant': int(k.participant), 'version': int(k.version)}
                    for k in msg.table
                ],
            }
        )

    def _on_states(self, msg: NegotiationStates):
        self.events['negotiation_states'].append(
            {
                't_wall': time.monotonic(),
                'active_count': len(msg.negotiations),
                'conflicts': [
                    {
                        'conflict_version': int(n.status.conflict_version),
                        'participants': [int(p) for p in n.status.participants],
                        'tree_nodes': len(n.tree),
                    }
                    for n in msg.negotiations
                ],
            }
        )

    def _on_statuses(self, msg: NegotiationStatuses):
        self.events['negotiation_statuses'].append(
            {
                't_wall': time.monotonic(),
                'active_count': len(msg.negotiations),
                'conflicts': [
                    {
                        'conflict_version': int(s.conflict_version),
                        'participants': [int(p) for p in s.participants],
                    }
                    for s in msg.negotiations
                ],
            }
        )

    def topic_qos_snapshot(self):
        topics = [
            '/rmf_traffic/negotiation_notice',
            '/rmf_traffic/negotiation_proposal',
            '/rmf_traffic/negotiation_conclusion',
            '/rmf_traffic/negotiation_states',
            '/rmf_traffic/negotiation_statuses',
            '/rmf_traffic/itinerary_set',
        ]
        snapshot = {}
        for topic in topics:
            pubs = self.get_publishers_info_by_topic(topic)
            subs = self.get_subscriptions_info_by_topic(topic)
            snapshot[topic] = {
                'publishers': [
                    {
                        'node': p.node_name,
                        'type': p.topic_type,
                        'reliability': str(p.qos_profile.reliability),
                        'durability': str(p.qos_profile.durability),
                        'depth': int(p.qos_profile.depth),
                    }
                    for p in pubs
                ],
                'subscribers_count': len(subs),
            }
        return snapshot


class ReproRobot:
    def __init__(self, name: str, initial_pose, config, fleet):
        self.name = name
        self.pose = list(initial_pose)
        self.inbox = queue.SimpleQueue()
        self.execution = None
        self.target = None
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
            raise RuntimeError(f'Failed to add robot {name}')

    def ready(self):
        return self.update_handle.more() is not None

    def step(self, dt=0.1, speed=0.8):
        while not self.inbox.empty():
            kind, data, ex = self.inbox.get_nowait()
            if kind == 'navigate':
                self.execution = ex
                self.target = [float(v) for v in data.position]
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
                if dist <= max(step_dist, 0.08):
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


def build_conflicting_route(robot2_traj):
    t0 = robot2_traj.time(0)
    t1 = robot2_traj.time(robot2_traj.size() - 1)
    t_mid = 0.5 * (t0 + t1)
    traj = rmf_schedule.Trajectory()
    traj.insert(
        t0,
        np.array([4.0, 0.0, math.pi], dtype=float),
        np.array([-0.8, 0.0, 0.0], dtype=float),
    )
    traj.insert(
        t_mid,
        np.array([0.0, 0.0, math.pi], dtype=float),
        np.array([-0.8, 0.0, 0.0], dtype=float),
    )
    traj.insert(
        t1,
        np.array([-4.0, 0.0, math.pi], dtype=float),
        np.array([-0.8, 0.0, 0.0], dtype=float),
    )
    return rmf_schedule.Route(LEVEL, traj)


def main():
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('/tmp/repro_evidence.json')
    cfg_dir = Path(__file__).parent / 'config'

    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    observer = NegotiationObserver()
    executor = SingleThreadedExecutor()
    executor.add_node(observer)

    config = EFC.FleetConfiguration.from_config_files(
        str(cfg_dir / 'fleet.yaml'), str(cfg_dir / 'graph.yaml')
    )
    adapter = rmf_adapter.Adapter.make('negotiation_repro_adapter', wait_time=timedelta(seconds=15))
    if adapter is None:
        raise RuntimeError('RMF Traffic Schedule unavailable')
    adapter.start()
    fleet = adapter.add_easy_fleet(config)
    if fleet is None:
        raise RuntimeError('Failed to add easy fleet')

    robot1 = ReproRobot('robot1', [4.0, 0.0, math.pi], config, fleet)
    robot2 = ReproRobot('robot2', [-4.0, 0.0, 0.0], config, fleet)

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline and not (robot1.ready() and robot2.ready()):
        executor.spin_once(timeout_sec=0.1)
    if not (robot1.ready() and robot2.ready()):
        raise RuntimeError('Robots failed to finish enrollment')

    for r in (robot1, robot2):
        c = r.update_handle.more().commission()
        c.accept_dispatched_tasks = False
        c.accept_direct_tasks = True
        c.perform_idle_behavior = False
        r.update_handle.more().set_commission(c)

    p1 = robot1.update_handle.more().unstable_get_participant()
    p2 = robot2.update_handle.more().unstable_get_participant()
    participants_info = {
        'robot1_participant_id': int(p1.id),
        'robot2_participant_id': int(p2.id),
    }

    direct_resp = {}
    task_req = {
        'category': 'compose',
        'description': {
            'category': 'go_to_place',
            'phases': [
                {
                    'activity': {
                        'category': 'go_to_place',
                        'description': {'one_of': [{'waypoint': 'east_wait'}]},
                    }
                }
            ],
        },
        'unix_millis_earliest_start_time': int(time.time() * 1000),
    }
    robot2.update_handle.more().submit_direct_request(
        task_req,
        'repro-r2-go-east',
        lambda resp: direct_resp.update({'response': resp}),
    )

    conflict_injected = False
    end_time = time.monotonic() + 25.0
    while time.monotonic() < end_time and rclpy.ok():
        executor.spin_once(timeout_sec=0.05)
        robot1.step(dt=0.05)
        robot2.step(dt=0.05)

        if not conflict_injected:
            itin2 = p2.get_itinerary()
            if itin2:
                route1 = build_conflicting_route(itin2[0].trajectory)
                p1.set_itinerary([route1])
                conflict_injected = True

        if (
            conflict_injected
            and observer.events['negotiation_notice']
            and observer.events['negotiation_conclusion']
            and len(observer.events['itinerary_set']) >= 3
        ):
            # Allow a brief window to capture final states/acks
            if time.monotonic() - observer.events['negotiation_conclusion'][-1]['t_wall'] > 0.5:
                break

        time.sleep(0.05)

    qos_snapshot = observer.topic_qos_snapshot()
    result = {
        'participants': participants_info,
        'direct_request_response': direct_resp.get('response'),
        'conflict_injected': conflict_injected,
        'counts': {k: len(v) for k, v in observer.events.items()},
        'topic_qos': qos_snapshot,
        'events': observer.events,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2))
    print(json.dumps({'participants': participants_info, 'counts': result['counts']}, indent=2))

    adapter.stop()
    observer.destroy_node()
    executor.shutdown()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
