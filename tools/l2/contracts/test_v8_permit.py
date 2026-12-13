"""Run with the pinned A01 repair_database package on PYTHONPATH."""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import rclpy
from repair_database.db import RepairDB
from repair_database.request_ledger import RequestLedger

from repair_rmf.adapter import FleetAdapter, RobotUnit
from repair_rmf.ownership import consume_move_permit, owned


@pytest.fixture
def booking(tmp_path):
    start = time.time()
    db = RepairDB(str(tmp_path / 'control.db'))
    ledger = RequestLedger(db)
    assert db.schema_version == 8
    assert ledger.register('fixture', {'type': 'robot_task_request'}, 'repair:165', 'robot1', 'charge_A')
    assert ledger.claim('fixture', (3.0, 0.0), [0.0, -1.0, 4.0, 1.0])
    try:
        yield Path(db.path), ledger, start, ledger.get('fixture')['wire_request_id']
    finally:
        db.close()


def test_v8_final_grant_excludes_segments_and_replacements(booking):
    path, ledger, start, wire = booking

    def consume(target, robot='robot1', pose=(0.0, 0.0), started=start):
        return consume_move_permit(path, wire, robot, started, pose, target, True)

    assert owned(path, wire, 'robot1', started_at=start) == (True, '')
    assert consume((1.0, 0.0)) == (False, 'unexpected_move_target')
    assert consume((3.0, 0.0), 'robot2') == (False, 'not_owned_by_control')
    assert consume((3.0, 0.0), pose=(-1.0, 0.0)) == (False, 'outside_move_partition')
    assert consume((float('nan'), 0.0)) == (False, 'invalid_move_permit')
    lock = Barrier(2)

    def contender():
        lock.wait(timeout=5)
        return consume((3.0, 0.0))

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(contender), pool.submit(contender)
        assert sorted((first.result(), second.result())) == [(False, 'no_unused_move_permit'), (True, '')]
    assert consume((3.0, 0.0)) == (False, 'no_unused_move_permit')
    assert consume((3.0, 0.0), started=time.time()) == (False, 'not_owned_by_control')
    assert ledger.get('fixture')['released_at'] is None
    assert owned(path, wire, 'robot1', started_at=start) == (True, '')
    with sqlite3.connect(path) as connection:
        assert connection.execute('SELECT consumed_at FROM rmf_execution_grants').fetchone()[0]


def test_direct_dispatch_consumes_permit_before_sending(booking):
    path, _, start, wire = booking
    handle = SimpleNamespace(current_task_id=lambda: wire)
    unit = SimpleNamespace(node=SimpleNamespace(ownership_db=path, ownership_started_at=start,
                                                require_move_permit=True, allow_concurrent=True),
                           update_handle=SimpleNamespace(more=lambda: handle), name='robot1',
                           motion=None, available=True, pose=(0., 0., 0.), goal_timeout=1.,
                           cancel_task=Mock(), send_goal=Mock(), get_logger=Mock())
    execution = Mock(okay=lambda: True)

    def target(x):
        return SimpleNamespace(position=(x, 0., 0.), map='L1', dock=None, speed_limit=None)

    RobotUnit.navigate(unit, target(1.), execution)
    unit.send_goal.assert_not_called()
    unit.cancel_task.assert_called_once_with(wire, 'unexpected_move_target')
    RobotUnit.navigate(unit, target(3.), execution)
    unit.send_goal.assert_called_once()
    unit.motion = None  # A later Action for the same physical booking has no remaining grant.
    RobotUnit.navigate(unit, target(3.), execution)
    unit.send_goal.assert_called_once()
    assert unit.cancel_task.call_args.args == (wire, 'no_unused_move_permit')


def test_strict_and_v8_one_shot_cannot_start_together(tmp_path):
    rclpy.init(args=['--ros-args', '-p', 'require_move_permit:=true',
                     '-p', 'strict_traffic:=true', '-p', 'allow_concurrent_motion:=true',
                     '-p', 'robots:=robot1,robot2', '-p', f'ownership_db:={tmp_path}/control.db'])
    try:
        with pytest.raises(ValueError, match='direct \\(non-strict\\) motion'):
            FleetAdapter()
    finally:
        rclpy.try_shutdown()
