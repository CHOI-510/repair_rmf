#!/usr/bin/env python3
"""Standalone two-robot CPU fixture for the real Jazzy EasyFullControl adapter."""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
from queue import SimpleQueue
from threading import Thread
from websockets.sync.server import serve
import time

import numpy as np
import rclpy
import rmf_adapter
from rmf_adapter import easy_full_control as efc
from rmf_adapter.fleet_update_handle import Confirmation
from std_msgs.msg import String
from rclpy.executors import ExternalShutdownException
from rclpy.qos import DurabilityPolicy, QoSProfile

PLACES = {'charge_A': (0, 0), 'service': (3, 0), 'charge_B': (9, 0)}


def log(event, robot, task_id=None, **details):
    print(json.dumps(dict(event_type=event, robot_id=robot, task_id=task_id,
                          timestamp=time.time(), clock_type='unix_wall_seconds',
                          **details)), flush=True)


class Robot:
    def __init__(self, name, at, fleet, config, offline, reservation, args):
        self.name = name
        self.at = (*PLACES[at], 0.0)
        self.inbox = SimpleQueue()
        self.active = None
        self.done_actions = set()
        self.quarantine = False
        self.offline = offline
        self.reservation = reservation
        self.args = args
        self.late_moves = []
        self.commissioned = False
        self.stale_at = None
        callbacks = efc.RobotCallbacks(
            lambda destination, execution: self.inbox.put(('move', destination, execution)),
            lambda token: self.inbox.put(('stop', token, None)),
            lambda category, description, execution: self.inbox.put(
                ('action', (category, description), execution)
            ),
        )
        self.callbacks = callbacks
        self.handle = fleet.add_robot(name, self.state(), config, callbacks)
        if self.handle is None:
            raise RuntimeError(f'failed to enroll {name}')

    def state(self):
        return efc.RobotState('L1', np.array(self.at), 1.0)

    def fail(self, task, reason):
        self.quarantine = True
        self.commission(False)
        log('fixture_fault', self.name, task, failure_reason=reason)
        self.handle.more().cancel_task(task, [reason], lambda accepted:
                                       log('fixture_cancel_ack', self.name, task, accepted=accepted))

    def commission(self, enabled):
        more = self.handle.more()
        commission = more.commission()
        commission.accept_dispatched_tasks = enabled
        commission.accept_direct_tasks = enabled
        more.set_commission(commission)

    def stop_active(self):
        kind, execution, task, data, deadline = self.active
        self.active = None
        if kind == 'action':
            self.quarantine = True
            self.commission(False)
        elif self.args.late_move_result:
            self.late_moves.append((deadline, execution, task, data))
        log('fixture_stop_confirmed', self.name, task, pose=list(self.at))

    def complete_move(self, execution, task, destination):
        if (self.active is None or self.active[1] is not execution
            or self.active[2] != task or not execution.okay()):
            log('fixture_late_result_ignored', self.name, task, pose=list(self.at))
            return
        self.at = tuple(destination.position)
        self.complete('move', execution, task)

    def complete(self, kind, execution, task):
        self.active = None
        self.handle.update(self.state(), execution.identifier)
        log('fixture_' + kind + '_finish', self.name, task)
        execution.finished()

    def tick(self):
        now = time.monotonic()
        for deadline, execution, task, destination in self.late_moves[:]:
            if now >= deadline:
                self.late_moves.remove((deadline, execution, task, destination))
                self.complete_move(execution, task, destination)
        more = self.handle.more()
        if more is None:
            return
        if not self.commissioned:
            self.commissioned = True
            self.commission(not self.offline)
            if self.offline:
                more.override_status('offline')
            log('fixture_ready', self.name, offline=self.offline)
            if self.args.stale == self.name:
                self.stale_at = now + 1
        if self.stale_at is not None and now >= self.stale_at:
            self.stale_at = None
            self.offline = True
            self.commission(False)
            more.override_status('offline')
            log('fixture_stale', self.name, failure_reason='injected_pose_dropout')
        while not self.inbox.empty():
            kind, data, execution = self.inbox.get_nowait()
            if kind == 'stop':
                if self.active and self.active[1].identifier.is_same(data):
                    self.stop_active()
                continue
            task = more.current_task_id()
            if not execution.okay():
                continue
            if self.active and not self.active[1].okay():
                self.stop_active()
            if self.quarantine or self.offline or self.active:
                self.fail(task, 'fixture_unavailable')
                continue
            if kind == 'action':
                category, desc = data
                key = (task, desc.get('waypoint')) if isinstance(desc, dict) else None
                if (category != 'fake_service' or key is None or key in self.done_actions
                    or self.reservation.get('authorized_robot') != self.name
                    or self.reservation.get('owner') is not None
                    or key[1] != 'service' or tuple(self.at[:2]) != PLACES['service']
                    or desc.get('outcome') not in {'success', 'failure', 'timeout'}):
                    self.fail(task, 'invalid_action_or_missing_fixture_permit')
                    continue
                self.reservation['owner'] = (self.name, task)
                self.done_actions.add(key)
            duration = self.args.move_seconds if kind == 'move' else 1
            if kind == 'move' and task == self.args.slow_task:
                duration = self.args.slow_seconds
            self.active = (kind, execution, task, data, time.monotonic() + duration)
            log('fixture_' + kind + '_start', self.name, task)
        if not self.active:
            if not self.offline:
                self.handle.update(self.state(), None)
            return
        kind, execution, task, data, deadline = self.active
        if not execution.okay():
            self.stop_active()
            return
        if time.monotonic() < deadline:
            return
        if kind == 'move':
            if self.args.fail_move == self.name:
                self.active = None
                self.fail(task, 'fake_move_failed')
                return
            self.complete_move(execution, task, data)
            return
        if data[1]['outcome'] != 'success':
            self.active = None
            self.fail(task, 'fake_equipment_' + data[1]['outcome'])
            return
        self.reservation['owner'] = None
        self.complete(kind, execution, task)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stale', choices=['robot1', 'robot2'])
    parser.add_argument('--offline', choices=['robot1', 'robot2'])
    parser.add_argument('--fail-move', choices=['robot1', 'robot2'])
    parser.add_argument('--move-seconds', type=float, default=1)
    parser.add_argument('--slow-task')
    parser.add_argument('--slow-seconds', type=float, default=9)
    parser.add_argument('--late-move-result', action='store_true')
    args = parser.parse_args()
    if not (0 < args.move_seconds <= 30 and 0 < args.slow_seconds <= 30):
        parser.error('fixture movement durations must be in (0, 30]')
    if os.getenv('ROS_DOMAIN_ID') != '153' or os.getenv('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST':
        parser.error('use dedicated localhost domain 153')
    config_dir = Path(__file__).resolve().parent / 'config'
    rclpy.init()
    rmf_adapter.init_rclcpp()
    adapter = rmf_adapter.Adapter.make('l3_fake_fleet', wait_time=timedelta(seconds=10))
    if adapter is None:
        raise RuntimeError('isolated traffic schedule unavailable')
    updates = SimpleQueue()

    def receive(connection):
        for message in connection:
            updates.put(json.loads(message))

    server = serve(receive, '127.0.0.1', 18763)
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    adapter.start()
    node = rclpy.create_node('l3_fake_clock')
    try:
        config = efc.FleetConfiguration.from_config_files(
            str(config_dir / 'fleet.yaml'), str(config_dir / 'graph.yaml'),
            'ws://127.0.0.1:18763')
        fleet = adapter.add_easy_fleet(config)
        if fleet is None:
            raise RuntimeError('fixture fleet configuration rejected')
        more = fleet.more()
        def consider(_description):
            confirmation = Confirmation()
            confirmation.accept()
            return confirmation

        more.consider_composed_requests(consider)
        more.add_performable_action('fake_service', consider)
        qos = QoSProfile(depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        state_pub = node.create_publisher(String, 'l3_task_state_updates', qos)
        reservation = {'authorized_robot': 'robot2', 'owner': None}
        robots = [
            Robot(name, at, fleet, config.get_known_robot_configuration(name), args.offline == name, reservation, args)
            for name, at in [('robot1', 'charge_A'), ('robot2', 'charge_B')]
        ]
        def tick():
            while not updates.empty():
                update = updates.get_nowait()
                if update.get('type') == 'task_state_update':
                    state_pub.publish(String(data=json.dumps(update)))
            for robot in robots:
                robot.tick()

        node.create_timer(0.05, tick)
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        adapter.stop()
        server.shutdown()
        server_thread.join(timeout=2)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
