import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from repair_rmf.adapter import FakeFleet, move_mode


class MoveModeTest(unittest.TestCase):
    def test_rules_when_enabled(self):
        self.assertEqual(move_mode(True, 'TRANSIT'), 'TRANSIT')
        self.assertEqual(move_mode(True, 'WAIT'), 'WAIT')
        self.assertEqual(move_mode(True, 'FINAL'), 'FINAL')

    def test_unknown_kind_is_final(self):
        self.assertEqual(move_mode(True), 'FINAL')

    def test_default_off_is_empty(self):
        for kind in (None, 'TRANSIT', 'WAIT', 'FINAL'):
            self.assertEqual(move_mode(False, kind), '')

    def test_navigate_goal_mode(self):
        for enabled, expected in ((False, ''), (True, 'FINAL')):
            sent = []
            node = SimpleNamespace(
                motion=None, name='r1', available=True, goal_timeout=5, pose=None,
                node=SimpleNamespace(move_mode_enabled=enabled, allow_concurrent=True),
                update_handle=SimpleNamespace(more=lambda: SimpleNamespace(current_task_id=lambda: 't')),
                send_goal=lambda m, g, a: (sent.append(g), Mock())[1],
                get_logger=Mock(), cancel_task=Mock(), fail=Mock(),
                other_robot_moving=lambda: False,
            )
            dest = SimpleNamespace(position=[1.0, 2.0, 0.0], map='L1', dock=None, speed_limit=None)
            execution = SimpleNamespace(identifier=object(), okay=lambda: True)
            import repair_rmf.adapter as a
            old = a.LEVEL
            a.LEVEL = 'L1'
            try:
                FakeFleet.navigate(node, dest, execution)
            finally:
                a.LEVEL = old
            self.assertEqual(sent[0].mode, expected)


class ClassifyTest(unittest.TestCase):
    def test_rules(self):
        from repair_rmf.adapter import classify_move
        self.assertEqual(classify_move('mid', 'goal'), 'TRANSIT')
        self.assertEqual(classify_move('goal', 'goal'), 'FINAL')
        self.assertEqual(classify_move('', 'goal'), 'FINAL')
        self.assertEqual(classify_move('mid', None), 'FINAL')

    def test_ledger_and_navigate(self):
        import sqlite3, tempfile, os, time
        import repair_rmf.adapter as a
        d = tempfile.mkdtemp(prefix='rmf_mode_')
        db = os.path.join(d, 'l.db')
        con = sqlite3.connect(db)
        con.execute('CREATE TABLE rmf_requests (wire_request_id, booking_id, robot_id, destination, '
                    'released_at, submitted_at, phase)')
        con.execute("INSERT INTO rmf_requests VALUES ('t','t','r1','goal',NULL,?,'accepted')", (time.time(),))
        con.commit(); con.close()
        modes = []
        for name in ('mid', 'goal', 'mid2'):   # 같은 이름 재방문은 FINAL 로 모호
            node = SimpleNamespace(
                motion=None, name='r1', available=True, goal_timeout=5, pose=None,
                node=SimpleNamespace(move_mode_enabled=True, allow_concurrent=True,
                                     ownership_db=db, ownership_started_at=0),
                update_handle=SimpleNamespace(more=lambda: SimpleNamespace(current_task_id=lambda: 't')),
                send_goal=lambda m, g, ap: (modes.append(g.mode), Mock())[1],
                get_logger=Mock(), cancel_task=Mock(), fail=Mock(), other_robot_moving=lambda: False,
            )
            dest = SimpleNamespace(position=[1.0, 2.0, 0.0], map='L1', dock=None, speed_limit=None, name=name)
            old = a.LEVEL; a.LEVEL = 'L1'
            try:
                FakeFleet.navigate(node, dest, SimpleNamespace(identifier=object(), okay=lambda: True))
            finally:
                a.LEVEL = old
        self.assertEqual(modes, ['TRANSIT', 'FINAL', 'TRANSIT'])
