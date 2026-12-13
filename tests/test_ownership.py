import sqlite3
from contextlib import closing

from repair_rmf.ownership import owned


def test_only_current_open_submission_of_that_robot_is_owned(tmp_path):
    db = tmp_path / 'control.db'
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute(
            'CREATE TABLE rmf_requests (wire_request_id TEXT, robot_id TEXT, phase TEXT, '
            'released_at REAL, submitted_at REAL, booking_id TEXT)'
        )
        connection.executemany('INSERT INTO rmf_requests VALUES (?,?,?,?,?,?)', [
            ('open', 'robot1', 'accepted', None, 20, 'open'),
            ('sending', 'robot1', 'submitting', None, 20, None),
            ('uncertain', 'robot1', 'uncertain', None, 20, None),
            ('done', 'robot1', 'terminal', 30, 20, 'done'),
            ('unsent', 'robot1', 'new', None, None, None),
            ('mismatch', 'robot1', 'accepted', None, 20, 'other-booking'),
            ('before-restart', 'robot1', 'accepted', None, 5, 'before-restart'),
        ])

    assert owned(db, 'before-restart', 'robot1', started_at=1) == (True, '')
    for task in ('open', 'sending', 'uncertain'):
        assert owned(db, task, 'robot1', started_at=10) == (True, '')
    for task in ('done', 'unsent', 'foreign', 'mismatch', 'before-restart'):
        assert owned(db, task, 'robot1', started_at=10) == (False, 'not_owned_by_control')
    assert owned(db, 'open', 'robot2', started_at=10) == (False, 'not_owned_by_control')


def test_unreadable_ledger_refuses_and_is_not_created(tmp_path):
    missing = tmp_path / 'none.db'
    assert not owned(missing, 'open', 'robot1', started_at=10)[0]
    assert not missing.exists()
