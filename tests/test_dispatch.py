"""L3-B: Dispatcher 입찰 작업의 소유권 · 입찰 참가 로봇 (관제 dispatch_eligible)."""
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from repair_rmf.ownership import owned


def make_ledger(tmp_path):
    db = tmp_path / 'control.db'
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            'CREATE TABLE rmf_requests (wire_request_id TEXT, robot_id TEXT, phase TEXT, '
            'released_at REAL, submitted_at REAL, booking_id TEXT)'
        )
        connection.executemany('INSERT INTO rmf_requests VALUES (?,?,?,?,?,?)', [
            ('w-unassigned', '*', 'accepted', None, 20, 'compose.dispatch-1'),
            ('w-assigned', 'robot2', 'accepted', None, 20, 'compose.dispatch-2'),
            ('w-sending', '*', 'submitting', None, 20, None),
            ('w-closed', '*', 'terminal', 30, 20, 'compose.dispatch-3'),
            ('w-old', '*', 'accepted', None, 5, 'compose.dispatch-4'),
        ])
    return db


def test_dispatched_booking_owned_while_unassigned_or_by_assigned_robot(tmp_path):
    db = make_ledger(tmp_path)
    assert owned(db, 'compose.dispatch-1', 'robot1', started_at=10) == (True, '')
    assert owned(db, 'compose.dispatch-1', 'robot2', started_at=10) == (True, '')
    assert owned(db, 'compose.dispatch-2', 'robot2', started_at=10) == (True, '')


@pytest.mark.parametrize('task, robot', [
    ('compose.dispatch-2', 'robot1'),      # 다른 로봇에 배정된 행
    ('compose.dispatch-3', 'robot1'),      # 닫힌 행
    ('compose.dispatch-4', 'robot1'),      # 이전 adapter 세션 행
    ('compose.dispatch-9', 'robot1'),      # 원장에 없는 booking
    ('w-unassigned', 'robot1'),            # 요청 id 로는 dispatch 행을 소유할 수 없다
])
def test_dispatched_booking_refused(tmp_path, task, robot):
    db = make_ledger(tmp_path)
    assert owned(db, task, robot, started_at=10) == (False, 'not_owned_by_control')


def test_dispatch_eligible_snapshot_and_commission():
    pytest.importorskip('rmf_adapter')
    from std_msgs.msg import String
    from repair_rmf.adapter import FleetAdapter, RobotUnit
    node = SimpleNamespace(accept_dispatched=True, dispatch_eligible=frozenset(),
                           get_logger=lambda: SimpleNamespace(info=lambda *_: None))
    FleetAdapter.on_dispatch_eligible(node, String(data=json.dumps({'seq': 1, 'eligible': ['robot1']})))
    assert node.dispatch_eligible == {'robot1'}
    unit = SimpleNamespace(node=node, name='robot1')
    assert RobotUnit.dispatch_allowed(unit)
    FleetAdapter.on_dispatch_eligible(node, String(data='broken'))
    assert node.dispatch_eligible == frozenset() and not RobotUnit.dispatch_allowed(unit)
    node.accept_dispatched = False
    node.dispatch_eligible = frozenset({'robot1'})
    assert not RobotUnit.dispatch_allowed(unit)            # 파라미터 꺼짐 = 지금 동작
