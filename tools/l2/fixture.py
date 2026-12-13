"""Fixture-only controls around the production Adapter."""
import sys
import time
from datetime import timedelta
from pathlib import Path

import rclpy
import rmf_adapter
from rclpy.signals import SignalHandlerOptions
from std_msgs.msg import String
from std_srvs.srv import SetBool

from conflict_fixture import inject_conflict
from repair_rmf.adapter import FleetAdapter, TrafficRobot, spin


class QATrafficRobot(TrafficRobot):
    def __init__(self, node, name):
        super().__init__(node, name)
        self.qa_ack_deadline = None
        self.qa_ack_peer = None
        self.qa_acks = []

    def on_negotiation_ack(self, message):
        for ack in message.acknowledgments:
            if (self.qa_ack_deadline is not None and time.monotonic() < self.qa_ack_deadline
                    and ack.participant == self.qa_ack_peer):
                self.qa_acks.append((message.conflict_version, ack))
                self.get_logger().info(f'QA_ACK_HELD conflict={message.conflict_version} participant={ack.participant}')
                continue
            self.agreements.acknowledge_entry(message.conflict_version, ack)

    def release_qa_acks(self):
        if self.qa_ack_deadline is None or time.monotonic() < self.qa_ack_deadline:
            return
        self.qa_ack_deadline = None
        for conflict, ack in self.qa_acks:
            self.agreements.acknowledge_entry(conflict, ack)
            self.get_logger().info(f'QA_ACK_RELEASED conflict={conflict} participant={ack.participant}')
        self.qa_acks.clear()

    def tick(self):
        self.release_qa_acks()
        super().tick()


class QADepartureDelayRobot(TrafficRobot):
    """Exercise an actual Schedule Delay before the first authorized dispatch."""

    delay_version = None

    def dispatch_pending(self):
        participant = self.participant()
        if self.delay_version is None:
            if (self.pending is None or self.pending.plan_id != participant.current_plan_id
                    or not self.agreements.approved_pair(participant.id, self.itineraries.set_versions)):
                return super().dispatch_pending()
            self.delay_version = self.itineraries.versions[participant.id] + 1
            participant.delay += timedelta(seconds=2)
            self.get_logger().info(f'QA_DEPARTURE_DELAY version={self.delay_version} seconds=2')
            return
        if self.itineraries.versions.get(participant.id, -1) < self.delay_version:
            return
        super().dispatch_pending()


class QALeaseLossRobot(TrafficRobot):
    qa_mute_command = False

    def publish_command(self, motion):
        if not self.qa_mute_command:
            super().publish_command(motion)


def setup(node):
    robots = node.units
    pair_submitted = False
    ledger = None
    if node.ownership_db:
        from repair_database.db import RepairDB
        from repair_database.request_ledger import RequestLedger

        ledger = RequestLedger(RepairDB(node.ownership_db))
        assert ledger.db.schema_version == 8

    def accepted(name, task_id, reply):
        if ledger is not None:
            ledger.acknowledge(task_id, reply)
        robots[0].get_logger().info(f'PAIR_RESPONSE {name} success={reply.get("success")}')

    def request_pair(_request, response):
        nonlocal pair_submitted
        if pair_submitted or any(not robot.available or robot.update_handle.more().current_task_id()
               for robot in robots):
            response.message = 'requires two commissioned idle robots and a fresh fixture'
            return response
        pair_submitted = True
        start = node.get_clock().now().nanoseconds // 1_000_000
        for index, robot in enumerate(robots, 1):
            task_id = f'bidirectional-{robot.name}'
            waypoint = f'r{index}_goal'
            request = {
                'category': 'compose',
                'description': {'category': 'go_to_place', 'phases': [{'activity': {
                    'category': 'go_to_place',
                    'description': {'one_of': [{'waypoint': waypoint}]},
                }}]},
                'unix_millis_earliest_start_time': start,
            }
            if ledger is not None:
                payload = dict(type='robot_task_request', fleet='repair', robot=robot.name, request=request)
                assert ledger.register(task_id, payload, 'repair:165', robot.name, waypoint)
                # Retain stable verifier task IDs while using the real v8 claim and acknowledgement.
                ledger.db._exec('UPDATE rmf_requests SET wire_request_id=? WHERE request_id=?',
                                (task_id, task_id))
                assert ledger.claim(task_id, (6.0 if index == 1 else -6.0, 2.0))
            robot.update_handle.more().submit_direct_request(
                request, task_id,
                lambda reply, name=robot.name, booking=task_id: accepted(name, booking, reply),
            )
        response.success = True
        return response

    def seed_conflict():
        # The planner can avoid conflict before both initial tasks reach the
        # schedule. Publish the existing head-on fixture if that happens.
        if not pair_submitted:
            return
        if any(robot.agreements.latest for robot in robots):
            seed_timer.cancel()
            return
        if all(robot.pending is not None and time.monotonic() - robot.pending.queued > 0.5
               for robot in robots):
            seed_timer.cancel()
            inject_conflict(node.adapter, robots, 'INJECT_INITIAL_CONFLICT')

    if '--moving-lease-loss' in sys.argv:
        def cut_lease(_request, response):
            robot = robots[1]
            response.success = robot.motion is not None and robot.motion.handle is not None
            if response.success:
                robot.qa_mute_command = True
                robot.get_logger().info('QA_COMMAND_LEASE_MUTED')
            return response

        node.create_service(SetBool, '/l2/test_lease_loss', cut_lease)

    seed_timer = node.create_timer(0.2, seed_conflict)
    node.create_service(SetBool, '/l2/test_bidirectional_pair', request_pair)
    if '--moving-replan' in sys.argv[2:]:
        injected = False
        stubborn = []

        def conflict_while_moving(_request, response):
            nonlocal injected
            if injected or any(not robot.available or robot.motion is None
                               or robot.motion.handle is None or robot.motion.stopping
                               for robot in robots):
                response.message = 'requires two active MoveTo Actions'
                return response
            injected = True
            if '--moving-reject' in sys.argv[2:]:
                stubborn.extend(robot.update_handle.more().unstable_be_stubborn() for robot in robots)
            if '--moving-ack-delay' in sys.argv[2:]:
                peer_id = robots[1].update_handle.more().unstable_get_participant().id
                for robot in robots:
                    robot.qa_ack_deadline = time.monotonic() + 2.5
                    robot.qa_ack_peer = peer_id
            if '--moving-lane-close' in sys.argv[2:]:
                node.on_zone_locks(String(data='{"seq":1,"zones":["central"]}'))
                assert node.zone_lanes.closed == {4, 5, 6, 7}
                robots[0].get_logger().info('QA_LANE_CLOSED lanes=4,5,6,7')
            inject_conflict(node.adapter, robots, 'INJECT_MOVING_CONFLICT')
            response.success = True
            return response

        node.create_service(SetBool, '/l2/test_moving_conflict', conflict_while_moving)


def main():
    uri, *scenarios = sys.argv[1:]
    paths = Path(__file__).parent / 'config'
    rclpy.init(args=['--ros-args',
                     '-p', f'fleet_file:={paths / "bidirectional_fleet.yaml"}',
                     '-p', f'graph_file:={paths / "bidirectional.yaml"}',
                     '-p', f'server_uri:={uri}',
                     '-p', f'zone_lanes_file:={paths / "bidirectional_zones.yaml"}',
                     '-p', 'robots:=robot1,robot2',
                     '-p', 'strict_traffic:=true',
                     '-p', 'allow_concurrent_motion:=true',
                     '-p', 'goal_timeout_sec:=30.0',
                     *(['-p', f'ownership_db:={Path.cwd() / "strict-v8.db"}']
                       if '--v8-ledger' in scenarios else []),
                     *(['-p', 'require_l2_command:=true', '-p', 'l2_path_tolerance_m:=0.2']
                       if '--command-v1' in scenarios else []),
                     *(['-p', 'use_sim_time:=true', '-p', 'pose_source:=tf']
                       if '--sim-tf' in scenarios else [])],
               signal_handler_options=SignalHandlerOptions.NO)
    rmf_adapter.init_rclcpp()
    if '--moving-ack-delay' in scenarios:
        FleetAdapter.traffic_unit = QATrafficRobot
    elif '--moving-lease-loss' in scenarios:
        FleetAdapter.traffic_unit = QALeaseLossRobot
    elif '--departure-delay' in scenarios:
        FleetAdapter.traffic_unit = QADepartureDelayRobot
    spin(FleetAdapter, setup)


if __name__ == '__main__':
    main()
