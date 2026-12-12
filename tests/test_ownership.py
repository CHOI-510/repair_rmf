import sqlite3

from repair_rmf.ownership import owned


def ledger(path, rows):
    con = sqlite3.connect(path)
    with con:
        con.execute('CREATE TABLE rmf_requests (wire_request_id TEXT, robot_id TEXT, phase TEXT, released_at REAL)')
        con.executemany('INSERT INTO rmf_requests VALUES (?,?,?,?)', rows)
    con.close()


def test_only_an_open_request_of_that_robot_is_owned(tmp_path):
    db = tmp_path / 'c.db'
    ledger(db, [('open', 'robot1', 'accepted', None), ('sent', 'robot1', 'submitting', None),
                ('done', 'robot1', 'terminal', 1.0), ('unsent', 'robot1', 'new', None)])
    assert owned(db, 'open', 'robot1') == (True, '') and owned(db, 'sent', 'robot1')[0]
    for task, robot in (('done', 'robot1'), ('unsent', 'robot1'), ('unknown', 'robot1'), ('open', 'robot2')):
        assert owned(db, task, robot) == (False, 'not_owned_by_control')


def test_unreadable_ledger_refuses_and_is_not_created(tmp_path):
    missing = tmp_path / 'none.db'
    assert not owned(missing, 'open', 'robot1')[0] and not missing.exists()
