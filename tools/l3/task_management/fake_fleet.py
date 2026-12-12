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
from rclpy.qos import DurabilityPolicy, QoSProfile

PLACES = {'charge_A': (0, 0), 'service': (3, 0), 'charge_B': (9, 0)}


def log(event, robot, task_id=None, **details):
    print(json.dumps(dict(event_type=event, robot_id=robot, task_id=task_id,
                          timestamp=time.time(), clock_type='unix_wall_seconds',
                          **details)), flush=True)


class Robot:
    def __init__(self, name, at, fleet, config, offline, reservation):
        self.name = name
        self.at = (*PLACES[at], 0.0)
        self.inbox = SimpleQueue()
        self.active = None
        self.done_actions = set()
        self.quarantine = False
        self.offline = offline
        self.reservation = reservation
        self.commissioned = False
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

    def tick(self):
        more = self.handle.more()
        if more is None:
            return
        if not self.commissioned:
            self.commissioned = True
            self.commission(not self.offline)
            if self.offline:
                more.override_status('offline')
            log('fixture_ready', self.name, offline=self.offline)
        while not self.inbox.empty():
            kind, data, execution = self.inbox.get_nowait()
            if kind == 'stop':
                if self.active and self.active[1].identifier.is_same(data):
                    log('fixture_stop_confirmed', self.name, self.active[2])
                    self.active = None
                continue
            task = more.current_task_id()
            if not execution.okay():
                continue
            if self.active and not self.active[1].okay():
                log('fixture_stop_confirmed', self.name, self.active[2])
                self.active = None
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
            self.active = (kind, execution, task, data, time.monotonic() + 1)
            log('fixture_' + kind + '_start', self.name, task)
        if not self.active:
            if not self.offline:
                self.handle.update(self.state(), None)
            return
        kind, execution, task, data, deadline = self.active
        if not execution.okay():
            self.active = None
            log('fixture_stop_confirmed', self.name, task)
            return
        if time.monotonic() < deadline:
            return
        self.active = None
        if kind == 'move':
            self.at = tuple(data.position)
        elif data[1]['outcome'] != 'success':
            self.fail(task, 'fake_equipment_' + data[1]['outcome'])
            return
        if kind == 'action':
            self.reservation['owner'] = None
        self.handle.update(self.state(), execution.identifier)
        log('fixture_' + kind + '_finish', self.name, task)
        execution.finished()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline', choices=['robot1', 'robot2'])
    args = parser.parse_args()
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
            Robot(name, at, fleet, config.get_known_robot_configuration(name), args.offline == name, reservation)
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
    except KeyboardInterrupt:
        pass
    finally:
        adapter.stop()
        server.shutdown()
        server_thread.join(timeout=2)
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
