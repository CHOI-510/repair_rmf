import json
import math
from concurrent.futures import Future
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from unittest.mock import Mock

from repair_rmf.adapter import RobotUnit
from repair_rmf.traffic import StrictTraffic, path_deviation
from std_msgs.msg import String

from command_fake import CommandFake

FIXTURE = json.loads(Path(__file__).with_name('nav2-command-v1.json').read_text())


def test_adapter_binds_action_uuid_and_revokes_before_cancel():
    outbound = []
    unit = SimpleNamespace(name='robot1', session=FIXTURE['authorize']['session'], commands=Mock(),
                           action=Mock(), set_available=Mock(), get_logger=Mock(),
                           request_action_cancel=Mock())
    unit.commands.publish.side_effect = lambda msg: outbound.append(json.loads(msg.data))
    unit.request_action_cancel.side_effect = lambda _: outbound.append('cancel')
    fixture = FIXTURE['authorize']
    segment = {key: fixture[key] for key in ('participant', 'plan', 'set_revision', 'itinerary_version',
                                           'map', 'waypoints')}
    motion = SimpleNamespace(task_id=fixture['booking'], target=fixture['target'], command=None,
                             stopping=False, result=None, handle=object())
    StrictTraffic.send_goal(unit, motion, Mock(), segment)
    uuid = bytes(unit.action.send_goal_async.call_args.kwargs['goal_uuid'].uuid).hex()
    assert outbound == [dict(fixture, goal_uuid=uuid)]
    # Exercise the real inherited transitions without a live RMF instance.
    class ContractUnit(StrictTraffic, RobotUnit):
        pass

    concrete = ContractUnit.__new__(ContractUnit)
    concrete.__dict__.update(vars(unit))
    concrete.stop_motion(motion, 'replacement')
    assert outbound[1:] == [dict(FIXTURE['revoke'], goal_uuid=uuid), 'cancel']


def test_revoked_uuid_cannot_be_restaged():
    unit = SimpleNamespace(robot='robot1', commands={}, retired=set(), used=set(), command_lock=Lock())
    for stage in ['authorize', 'revoke', 'authorize']:
        CommandFake.receive_command(unit, String(data=json.dumps(FIXTURE[stage])))
    assert unit.retired == {FIXTURE['authorize']['goal_uuid']} and not unit.commands


def test_path_deviation_detects_shortcut_and_handles_waits():
    waypoints = FIXTURE['authorize']['waypoints']
    assert path_deviation((1, 0.0, 0), waypoints) == 0.0
    assert math.isclose(path_deviation((1, 0.4, 0), waypoints), 0.4)
    assert math.isclose(path_deviation((-0.3, 0, 0), waypoints), 0.3)


def test_late_old_terminal_cannot_clear_replacement():
    unit = SimpleNamespace(motion=object())
    terminal = Future()
    terminal.set_exception(RuntimeError('stale response'))
    RobotUnit.on_result(unit, object(), terminal)
    assert unit.motion is not None
