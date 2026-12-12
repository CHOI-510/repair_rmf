"""Exercise ledger restarts in independent per-request processes against real RMF."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from request_ledger import RequestLedger


class RecoveryRun:
    def __init__(self, out):
        self.out = out
        self.ledger = out / 'requests.sqlite'
        self.client = Path(__file__).with_name('task_client.py')
        self.children = []
        self.results = []

    def launch(self, label, key, *opts, target='service', direct=True, logged=True, robot='robot1'):
        args = [sys.executable, str(self.client), '--send', '--environment', 'fake',
                '--timeout', '12', '--robot-count', '2', '--run-id', self.out.name,
                '--source-sha', os.getenv('L3_SOURCE_SHA', ''), '--scenario', label,
                '--request-id', key]
        if logged:
            args += ['--ledger', str(self.ledger), '--ledger-scope', self.out.name]
        if direct:
            args += ['--fleet', 'l3_fake', '--robot', robot]
        if target:
            args += [target]
        with (self.out / f'{label}.json').open('w') as stdout, (
            self.out / f'{label}.stderr'
        ).open('w') as stderr:
            child = subprocess.Popen(args + list(opts), stdout=stdout, stderr=stderr)
        self.children.append(child)
        return label, child

    def finish(self, command, *, expected=None, crash=False):
        label, child = command
        code = child.wait(timeout=18)
        if crash:
            assert code == 86, (label, code)
            self.results.append({'scenario_id': label, 'exit_code': code, 'outcome': 'crash'})
            return None
        result = json.loads((self.out / f'{label}.json').read_text())
        outcome = result['outcome']
        self.results.append({'scenario_id': label, 'exit_code': code, 'outcome': outcome,
                             'booking_id': result.get('ledger', {}).get('booking_id')})
        if expected is not None:
            assert outcome in expected, (label, outcome, expected)
        return result

    def row(self, key):
        with RequestLedger(self.ledger) as ledger:
            return ledger.get(key)

    def log(self, source='fleet'):
        return (self.out / f'{source}.log').read_text()

    def until(self, predicate):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(.05)
        raise AssertionError('expected Core/fixture observation did not arrive')

    def starts(self, booking):
        return self.log().count(f'Beginning new task [{booking}]')

    def crash_window(self, name, point, phase, outcome='completed', direct=True):
        self.finish(self.launch(name + '_exit', name, '--test-crash', point, direct=direct),
                    crash=True)
        if phase is None:
            with RequestLedger(self.ledger) as ledger:
                assert ledger.db.execute('SELECT count(*) FROM requests WHERE request_id=?',
                                         (name,)).fetchone()[0] == 0
            before = None
        else:
            before = self.row(name)
            assert before['phase'] == phase, (name, before['phase'])
        result = self.finish(self.launch(name + '_restart', name, direct=direct), expected={outcome})
        after = self.row(name)
        if outcome == 'completed':
            assert self.starts(after['booking_id']) == 1
            if before and before['booking_id']:
                assert before['booking_id'] == after['booking_id'] == result['ledger']['booking_id']
        else:
            assert not after['booking_id'] and after['phase'] == 'uncertain'
            assert all(e['event_type'] != 'request_sent' for e in result['events'])
            if direct:
                assert self.starts(after['wire_request_id']) <= 1
            else:
                assert self.log('dispatcher').count('to a bidding queue') == 1
        return after

    def test(self):
        self.crash_window('A', 'before_register', None)
        self.crash_window('B', 'after_register', 'new')
        self.crash_window('C', 'after_publish', 'submitting', 'submission_uncertain')
        self.crash_window('D', 'before_booking', 'submitting', 'submission_uncertain', direct=False)
        for name, direct in [('C', True), ('D', False)]:
            expected = {'completed', 'submission_uncertain'}
            recovered = self.finish(self.launch(name + '_reconcile', name, '--reconcile',
                                                direct=direct), expected=expected)
            observed = recovered['ledger']['booking_id']
            if observed:
                assert self.starts(observed) == 1
            else:
                if direct:
                    assert self.starts(self.row(name)['wire_request_id']) <= 1
                else:
                    assert self.log('dispatcher').count('to a bidding queue') == 1
                    # Diagnostic booking known from the controlled run, never bound to the ledger.
                    self.finish(self.launch('D_booking_diagnostic', 'diagnostic', '--watch',
                                            'compose.dispatch-0', '--timeout', '7', target=None,
                                            direct=False, logged=False),
                                expected={'completed', 'timeout'})
            assert not any(e['event_type'] == 'request_sent' for e in recovered['events'])
        self.crash_window('E', 'after_booking', 'accepted')
        self.crash_window('F_before', 'before_terminal', 'accepted')
        finished = self.crash_window('F_after', 'after_terminal', 'terminal')

        cached = self.finish(self.launch('G_completed', 'F_after'), expected={'completed'})
        assert cached['ledger']['booking_id'] == finished['booking_id']
        self.finish(self.launch('G_other_payload', 'F_after', target='charge_A'),
                    expected={'idempotency_conflict'})
        self.finish(self.launch('G_other_type', 'F_after', direct=False),
                    expected={'idempotency_conflict'})

        first = self.launch('concurrent_first', 'active', target='charge_A')
        second = self.launch('concurrent_second', 'active', target='charge_A')
        self.until(lambda: 'Executing go_to_place [charge_A]' in self.log())
        self.finish(self.launch('active_replay', 'active', target='charge_A'),
                    expected={'completed', 'submission_uncertain', 'request_in_progress'})
        results = [self.finish(command, expected={'completed', 'submission_uncertain',
                                                  'request_in_progress'})
                   for command in (first, second)]
        booked = self.row('active')['booking_id']
        assert booked and self.starts(booked) == 1
        assert any(r['outcome'] == 'completed' and r['ledger']['booking_id'] == booked
                   for r in results)
        assert sum(e['event_type'] == 'request_sent' for r in results for e in r['events']) == 1

        self.finish(self.launch('reply_lost', 'lost', '--test-drop-reply', '--timeout', '6'),
                    expected={'timeout'})
        lost = self.row('lost')
        assert lost['phase'] == 'uncertain' and self.starts(lost['wire_request_id']) == 1
        self.finish(self.launch('reply_lost_replay', 'lost'), expected={'submission_uncertain'})
        assert self.starts(lost['wire_request_id']) == 1
        recovered = self.finish(self.launch('reply_lost_reconcile', 'lost', '--reconcile'),
                                expected={'completed'})
        assert recovered['ledger']['booking_id'] == lost['wire_request_id']
        assert all(e['event_type'] != 'request_sent' for e in recovered['events'])

        dispatched = self.finish(self.launch('dispatch_original', 'dispatch', direct=False),
                                 expected={'completed'})
        replay = self.finish(self.launch('dispatch_replay', 'dispatch', direct=False),
                             expected={'completed'})
        assert dispatched['ledger']['booking_id'] == replay['ledger']['booking_id']
        assert dispatched['ledger']['wire_request_id'] != dispatched['ledger']['booking_id']
        assert self.log('dispatcher').count('to a bidding queue') == 2

        pending = self.launch('canceled_original', 'canceled', target='charge_A')
        self.until(lambda: self.exists_with_booking('canceled'))
        booking = self.row('canceled')['booking_id']
        self.until(lambda: any(json.loads(line).get('task_id') == booking
                               and 'fixture_move_start' in line for line in self.log().splitlines()
                               if line.startswith('{') and line.endswith('}')))
        self.finish(self.launch('canceled_api', 'cancel-api', '--cancel', booking,
                                target=None, direct=False, logged=False), expected={'canceled'})
        self.finish(pending, expected={'canceled'})
        replay = self.finish(self.launch('canceled_replay', 'canceled', target='charge_A'),
                             expected={'canceled'})
        assert replay['ledger']['booking_id'] == booking and self.starts(booking) == 1

        fault = self.finish(self.launch('equipment_fault', 'fault', '--fake-action',
                                        'timeout', robot='robot2'), expected={'canceled'})
        fault_booking = fault['ledger']['booking_id']
        replay = self.finish(self.launch('equipment_fault_replay', 'fault', '--fake-action',
                                         'timeout', robot='robot2'), expected={'canceled'})
        assert replay['ledger']['booking_id'] == fault_booking and self.starts(fault_booking) == 1
        assert any('fake_equipment_timeout' in line and fault_booking in line
                   for line in self.log().splitlines())

    def exists_with_booking(self, key):
        try:
            return self.row(key)['booking_id'] is not None
        except TypeError:  # first submission has not registered yet
            return False

    def close(self):
        for child in self.children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
        (self.out / 'matrix.json').write_text(json.dumps(self.results, indent=2) + '\n')


if __name__ == '__main__':
    run = RecoveryRun(Path(sys.argv[1]))
    try:
        run.test()
    finally:
        run.close()
