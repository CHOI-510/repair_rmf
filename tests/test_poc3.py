"""PoC 3 판정 규칙: 종결 · 정지를 모르면 PASS 도 예약 해제도 아니다."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from poc3 import CANCELED, SUCCEEDED, graph_gate, judge  # noqa: E402

MOVE = {'task_status': 'completed', 'goals': {'a': SUCCEEDED}, 'success': True, 'still': True, 'held': True,
        'start': (0, 0, 0), 'end': (3.0, 0.05, 0.1), 'target': (3, 0, 0)}
CANCEL = {'task_status': 'canceled', 'goals': {'a': CANCELED}, 'still': True, 'held': True}


def test_move_pass_and_each_missing_evidence():
    assert judge('move', MOVE)['verdict'] == 'PASS'
    for change in ({'success': None}, {'end': (2.0, 0, 0)}, {'end': (3, 0, 1.0)}, {'start': (3, 0, 0)},
                   {'goals': {'a': SUCCEEDED, 'b': SUCCEEDED}}):
        assert judge('move', {**MOVE, **change})['verdict'] != 'PASS', change


def test_unknown_terminal_or_stop_keeps_reservation():
    for change in ({'goals': {'a': 2}}, {'still': False}, {'goals': {}}):
        result = judge('cancel', {**CANCEL, **change})
        assert result['verdict'] == 'UNVERIFIED' and result['keep_reservation'], change


def test_cancel():
    result = judge('cancel', CANCEL)
    assert result['verdict'] == 'PASS' and not result['keep_reservation']
    assert judge('cancel', {**CANCEL, 'task_status': 'completed'})['verdict'] == 'FAIL'


def test_graph_needs_a_measurement_for_every_waypoint():
    graph = {'levels': {'L1': {'vertices': [[0, 0, {'name': 'a'}], [1, 0, {'name': 'b'}]]}}}
    assert graph_gate(graph, {'a': [0, 0]}) == ['b']
    assert graph_gate(graph, {'a': [0, 0], 'b': [1.2, 0]}) == ['b']
    assert graph_gate(graph, {'a': [0, 0], 'b': [1, 0]}) == []


def test_watch_waits_for_a_start_pose_before_saying_ready(capsys):
    """첫 TF 가 늦게 와도 기준 pose 없이 READY 를 내지 않는다."""
    import types

    import poc3

    class Late:
        goals, tasks, calls = {}, {}, 0

        def spin(self, seconds=0.0):
            pass

        def still(self, seconds=1.0):
            self.calls += 1
            if self.calls <= 3:
                assert 'READY' not in capsys.readouterr().err
                return None
            return (0.0, 0.0, 0.0)

    previous = sys.modules.get('repair_interfaces.action')
    sys.modules['repair_interfaces.action'] = types.SimpleNamespace(MoveTo=None)
    try:
        args = types.SimpleNamespace(timeout=0.05, mode='move', target=(1.0, 0.0, 0.0))
        result = poc3.watch(Late(), args)
    finally:
        sys.modules.pop('repair_interfaces.action', None)
        if previous:
            sys.modules['repair_interfaces.action'] = previous
    assert result['evidence']['start'] == (0.0, 0.0, 0.0)
