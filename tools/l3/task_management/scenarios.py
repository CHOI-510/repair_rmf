"""Exercise independent RMF scenarios against the running isolated Fake fleet."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

CLIENT = Path(__file__).with_name('task_client.py')


class Run:
    def __init__(self, out):
        self.out = out
        self.children = {}

    def start(self, name, *args):
        with (self.out / f'{name}.json').open('w') as stdout, (
            self.out / f'{name}.stderr'
        ).open('w') as stderr:
            self.children[name] = subprocess.Popen(
                [sys.executable, str(CLIENT), '--send', '--environment', 'fake',
                 '--robot-count', '2', '--timeout', '12' if name == 'duplicate_replay' else '30', '--run-id', self.out.name,
                 '--source-sha', os.getenv('L3_SOURCE_SHA', ''), '--scenario', name, *args],
                stdout=stdout, stderr=stderr,
            )

    def wait(self, name, outcome):
        self.children[name].wait(timeout=35)
        result = json.loads((self.out / f'{name}.json').read_text())
        assert result['outcome'] == outcome, (name, result['outcome'])
        return result

    def events(self):
        return [json.loads(line) for line in (self.out / 'fleet.log').read_text().splitlines()
                if line.startswith('{') and line.endswith('}')]

    def event(self, kind, task=None, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for event in self.events():
                if event['event_type'] == kind and (task is None or event['task_id'] == task):
                    return event
            time.sleep(0.05)
        raise AssertionError((kind, task, 'not observed'))

    def direct(self, name, robot, *args, request_id=None):
        self.start(name, '--request-id', request_id or name, '--fleet', 'l3_fake',
                   '--robot', robot, *args)

    def close(self):
        for child in self.children.values():
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)


def assigned(result):
    return result['final_state']['assigned_to']['name']


def concurrent(run):
    run.direct('busy', 'robot1', 'service')
    busy = run.event('fixture_move_start', 'busy')
    run.direct('queued', 'robot1', 'service')
    run.start('auto_while_busy', 'charge_B')
    automatic = run.wait('auto_while_busy', 'completed')
    assert assigned(automatic) == 'robot2'
    sent = automatic['events'][0]['timestamp']
    assert busy['timestamp'] < sent
    run.start('external_cancel', '--cancel', 'busy')
    run.wait('external_cancel', 'canceled')
    run.wait('busy', 'canceled')
    stopped = run.event('fixture_stop_confirmed', 'busy')
    queued = run.event('fixture_move_start', 'queued')
    late = run.event('fixture_late_result_ignored', 'busy')
    run.wait('queued', 'completed')
    assert sent < stopped['timestamp'] <= queued['timestamp'] < late['timestamp']
    assert stopped['pose'] == late['pose']
    assert not any(e['task_id'] == 'busy' and e['event_type'] == 'fixture_move_finish'
                   for e in run.events())


def fault(run):
    run.direct('move_fault', 'robot1', 'service', 'charge_A')
    run.wait('move_fault', 'canceled')
    failure = run.event('fixture_fault', 'move_fault')
    assert failure['failure_reason'] == 'fake_move_failed'
    run.start('auto_after_fault', 'service')
    assert assigned(run.wait('auto_after_fault', 'completed')) == 'robot2'
    assert [e['event_type'] for e in run.events() if e['task_id'] == 'move_fault'] == [
        'fixture_move_start', 'fixture_fault', 'fixture_cancel_ack']


def offline(run):
    assert any(e.get('offline') and e['robot_id'] == 'robot1' for e in run.events())
    run.start('auto_with_offline', 'service')
    assert assigned(run.wait('auto_with_offline', 'completed')) == 'robot2'
    assert all(e['robot_id'] != 'robot1' for e in run.events() if e.get('task_id'))


def stale(run):
    dropped = run.event('fixture_stale')
    assert dropped['robot_id'] == 'robot1'
    run.start('auto_after_pose_dropout', 'service')
    assert assigned(run.wait('auto_after_pose_dropout', 'completed')) == 'robot2'
    assert all(e['robot_id'] != 'robot1' for e in run.events() if e.get('task_id'))


def cost_robot1(run):
    run.start('auto_with_robot2_offline', 'service')
    assert assigned(run.wait('auto_with_robot2_offline', 'completed')) == 'robot1'


def timeout(run):
    run.direct('equipment_timeout', 'robot2', '--fake-action', 'timeout', 'service', 'charge_B')
    run.wait('equipment_timeout', 'canceled')
    action = run.event('fixture_action_start', 'equipment_timeout')
    failure = run.event('fixture_fault', 'equipment_timeout')
    assert failure['failure_reason'] == 'fake_equipment_timeout'
    assert 1 <= failure['timestamp'] - action['timestamp'] < 2
    assert [e['event_type'] for e in run.events() if e['task_id'] == 'equipment_timeout'] == [
        'fixture_move_start', 'fixture_move_finish', 'fixture_action_start',
        'fixture_fault', 'fixture_cancel_ack']


def duplicate(run):
    run.direct('duplicate_original', 'robot1', 'service', request_id='repeated')
    run.wait('duplicate_original', 'completed')
    run.direct('duplicate_replay', 'robot1', 'service', request_id='repeated')
    child = run.children['duplicate_replay']
    child.wait(timeout=35)
    result = json.loads((run.out / 'duplicate_replay.json').read_text())
    started = [e for e in run.events() if e['task_id'] == 'repeated'
               and e['event_type'] == 'fixture_move_start']
    attempts = [line for line in (run.out / 'fleet.log').read_text().splitlines()
                if 'Beginning new task [repeated]' in line]
    assert len(started) == 1 and len(attempts) == 1, (result['outcome'], started, attempts)
    print(json.dumps({'replay_outcome': result['outcome'], 'moves': len(started),
                      'core_task_starts': len(attempts)}))


if __name__ == '__main__':
    output, suite = sys.argv[1:]
    run = Run(Path(output))
    suites = {fn.__name__: fn for fn in (concurrent, fault, offline, stale, cost_robot1, timeout, duplicate)}
    try:
        suites[suite](run)
    finally:
        run.close()
