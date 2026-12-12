"""Validate coordinator crash/dedup evidence captured by a future live injector.

Input is a JSON object with windows and duplicate. Each window records the
coordinator DB and ROS trace for a single request across a restart.
"""
import argparse
import json
from pathlib import Path

WINDOWS = (
    'persisted_before_send',
    'sent_before_response',
    'response_before_booking_persist',
)


def check(report):
    errors = []
    for window in WINDOWS:
        sample = report.get('windows', {}).get(window, {})
        expected_sends = 0 if window == WINDOWS[0] else 1
        if sample.get('sends_before_restart') != expected_sends:
            errors.append(f'{window}: incorrect fault boundary')
        if sample.get('sends_after_restart_before_reconcile') != 0:
            errors.append(f'{window}: resend before reconciliation')
        if sample.get('same_request_key') is not True or sample.get('same_request_id') is not True:
            errors.append(f'{window}: durable identity lost')
        if sample.get('destination_held_before_reconcile') is not True or sample.get('transit_held_before_reconcile') is not True:
            errors.append(f'{window}: reservation or transit released before reconciliation')
        stamps = [sample.get(field) for field in
                  ('reconciled_at', 'booking_resolved_at', 'action_inactive_at', 'stationary_at', 'released_at')]
        if (any(type(value) not in (int, float) for value in stamps)
                or not all(0 <= stamp <= stamps[-1] for stamp in stamps[:-1])):
            errors.append(f'{window}: release lacks prior reconciliation, booking, action or stationary evidence')

    duplicate = report.get('duplicate', {})
    for name, value in (
        ('send_count', 1), ('booking_count', 1), ('action_count', 1),
        ('same_payload_reused_booking', True), ('different_payload_rejected', True),
        ('same_payload_after_terminal_reused_booking', True),
    ):
        if duplicate.get(name) != value:
            errors.append(f'duplicate: expected {name}={value}')
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    args = parser.parse_args()
    errors = check(json.loads(args.trace.read_text()))
    print(json.dumps({'contract_assertions': 'FAIL' if errors else 'PASS', 'errors': errors}, indent=2))
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
