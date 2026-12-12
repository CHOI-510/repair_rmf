#!/usr/bin/env python3
"""Jazzy RMF task API client, dry-run by default."""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import uuid

from request_ledger import RequestLedger, TERMINAL

CRASH_POINTS = ('before_register', 'after_register', 'after_publish',
                'before_booking', 'after_booking', 'before_terminal', 'after_terminal')


def schemas(directory):
    return {
        path.stem: json.loads(path.read_text().split('R"raw_schema(', 1)[1]
                              .split(')raw_schema"', 1)[0])
        for path in directory.glob('*.hpp')
    }


def validate(payload, installed):
    from jsonschema import Draft202012Validator, RefResolver
    schema = installed[payload['type']]
    resolver = RefResolver.from_schema(
        schema, store={item['$id']: item for item in installed.values() if '$id' in item}
    )
    Draft202012Validator(schema, resolver=resolver).validate(payload)


def compose(waypoints, action_at=None):
    activities = [
        {'category': 'go_to_place', 'description': waypoint} for waypoint in waypoints
    ]
    if action_at is not None:
        activities.insert(1, {
            'category': 'perform_action',
            'description': {
                'category': 'fake_service',
                'description': {'waypoint': waypoints[0], 'outcome': action_at},
                'unix_millis_action_duration_estimate': 1000,
                'use_tool_sink': False,
            },
        })
    return {'category': 'compose', 'description': {
        'category': 'fake_workflow', 'phases': [{'activity': step} for step in activities]
    }}


def crash(args, point):
    if args.test_crash == point:
        print(f'fixture process exit at {point}', file=sys.stderr, flush=True)
        os._exit(86)


def make_event(args, request_id, kind, booking=None, state=None, reason=None,
               evidence_type='rmf_core'):
    state = state or {}
    assigned = state.get('assigned_to') or {}
    return {
        'schema_version': 1, 'run_id': args.run_id, 'scenario_id': args.scenario,
        'backend': 'rmf', 'environment': args.environment,
        'evidence_type': evidence_type, 'source_sha': args.source_sha,
        'robot_count': args.robot_count, 'event_type': kind,
        'timestamp': time.time(), 'clock_type': 'unix_wall_seconds',
        'request_id': request_id, 'task_id': (state.get('booking') or {}).get('id', booking),
        'fleet_id': assigned.get('group'), 'robot_id': assigned.get('name'),
        'activity_id': None, 'goal_uuid': None, 'status': state.get('status'),
        'failure_reason': reason, 'rmf_state': state or None,
    }


def record_event(args, request_id, kind, row, reason=None):
    event = make_event(args, request_id, kind, row['booking_id'], reason=reason,
                       evidence_type='request_ledger')
    event.update(ledger_phase=row['phase'], wire_request_id=row['wire_request_id'])
    return event


def send(args, payload, request_id, ledger=None):
    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from rmf_task_msgs.msg import ApiRequest, ApiResponse
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node('l3_task_' + uuid.uuid4().hex[:12])
    qos = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    responses, states, events = {}, {}, []
    booking = args.cancel or args.watch
    wire_id = request_id
    if ledger:
        row = ledger.get(request_id)
        wire_id = row['wire_request_id']
        booking = row['booking_id']

    def add(event_type, state=None, reason=None):
        events.append(make_event(args, request_id, event_type, booking, state, reason))

    def ledger_event(event_type, reason=None):
        events.append(record_event(args, request_id, event_type, ledger.get(request_id), reason))

    def persist_state(state):
        if not ledger:
            return
        status = state.get('status')
        if status in TERMINAL:
            crash(args, 'before_terminal')
        ledger.observe(request_id, state)
        if status in TERMINAL:
            crash(args, 'after_terminal')

    def response(msg):
        if msg.request_id == wire_id and not args.test_drop_reply:
            responses[msg.request_id] = json.loads(msg.json_msg)

    def update(msg):
        data = json.loads(msg.data)
        if data.get('type') != 'task_state_update':
            return
        state = data['data']
        task_id = state.get('booking', {}).get('id')
        if not task_id or (booking is not None and task_id != booking):
            return
        previous = states.get(task_id)
        if previous != state and (previous or {}).get('status') not in TERMINAL:
            states[task_id] = state
            if booking == task_id:
                add('state_update', state)
                persist_state(state)

    def reconcile(deadline):
        # A short read-only discovery window collects retained matching bookings.
        wait_until(lambda: False, min(time.monotonic() + 4, deadline))
        candidates = [
            state for task_id, state in states.items()
            if f'l3-idem-{wire_id}' in (state['booking'].get('labels') or ())
            and (payload['type'] != 'robot_task_request' or (
                task_id == wire_id
                and state.get('assigned_to') == {'group': payload['fleet'], 'name': payload['robot']}
            ))
        ]
        if len(candidates) != 1:
            reason = 'no_correlated_booking' if not candidates else 'ambiguous_correlated_booking'
            ledger.uncertain(request_id, reason)
            ledger_event('request_reconciliation_unresolved', reason)
            return {'events': events, 'outcome': 'submission_uncertain'}
        state = candidates[0]
        if ledger.recover(request_id, state):
            ledger_event('request_reconciled')
        recovered_booking = ledger.get(request_id)['booking_id']
        if recovered_booking != state['booking']['id']:
            return {'events': events, 'outcome': 'submission_uncertain'}
        return watch_booking(recovered_booking, deadline)

    def watch_booking(task_id, deadline):
        nonlocal booking
        booking = task_id
        wait_until(lambda: states.get(booking, {}).get('status') in TERMINAL, deadline)
        final = states.get(booking, {})
        return {'events': events, 'outcome': final.get('status', 'timeout'), 'final_state': final}

    def wait_until(predicate, deadline):
        while not predicate() and time.monotonic() < deadline:
            rclpy.spin_once(node, timeout_sec=0.1)
        return predicate()

    pub = node.create_publisher(ApiRequest, 'task_api_requests', qos)
    node.create_subscription(ApiResponse, 'task_api_responses', response, 10)
    node.create_subscription(String, 'l3_task_state_updates', update,
                             QoSProfile(depth=100, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    try:
        deadline = time.monotonic() + args.timeout
        if args.watch or (ledger and booking):
            if ledger:
                ledger_event('request_recovery_observe')
            return watch_booking(booking, deadline)
        if args.reconcile:
            if ledger.get(request_id)['phase'] == 'new':
                ledger_event('request_reconciliation_unresolved', 'not_submitted')
                return {'events': events, 'outcome': 'submission_uncertain'}
            return reconcile(deadline)
        if ledger and ledger.get(request_id)['phase'] != 'new':
            ledger.uncertain(request_id, 'submission_in_doubt')
            ledger_event('request_replay_blocked', 'submission_in_doubt')
            return {'events': events, 'outcome': 'submission_uncertain'}
        if not wait_until(lambda: pub.get_subscription_count() > 0, deadline):
            add('timeout', reason='no_request_subscriber')
            return {'events': events, 'outcome': 'timeout'}
        if ledger and not ledger.claim(request_id):
            ledger_event('request_replay_blocked', 'another_process_claimed_request')
            return {'events': events, 'outcome': 'request_in_progress'}
        wire_payload = payload
        if ledger:
            request = payload['request']
            wire_payload = {**payload, 'request': {
                **request, 'labels': [*request.get('labels', []), f'l3-idem-{wire_id}']
            }}
        pub.publish(ApiRequest(request_id=wire_id, json_msg=json.dumps(wire_payload)))
        if args.test_crash == 'after_publish':
            # DDS acknowledgement is transport evidence only.
            from rclpy.duration import Duration
            pub.wait_for_all_acked(Duration(seconds=2))
            crash(args, 'after_publish')
        add('request_sent')
        if not wait_until(lambda: wire_id in responses, deadline):
            add('timeout', reason='no_api_response')
            if ledger:
                ledger.uncertain(request_id, 'no_api_response')
                ledger_event('request_submission_uncertain', 'no_api_response')
            return {'events': events, 'outcome': 'timeout'}
        reply = responses[wire_id]
        if ledger:
            crash(args, 'before_booking')
            ledger.acknowledge(request_id, reply)
            crash(args, 'after_booking')
            if ledger.get(request_id)['phase'] == 'uncertain':
                ledger_event('request_submission_uncertain', 'ambiguous_rmf_response')
                return {'events': events, 'outcome': 'submission_uncertain', 'response': reply}
        if reply.get('success') is not True:
            add('request_rejected', reason=reply.get('errors'))
            return {'events': events, 'outcome': 'rejected', 'response': reply}
        state = reply.get('state') or {}
        booking = booking or (state.get('booking') or {}).get('id')
        add('request_acknowledged', state)
        if not booking:
            return {'events': events, 'outcome': 'missing_booking', 'response': reply}
        if booking not in states and state:
            states[booking] = state
        if booking in states:
            persist_state(states[booking])
        wait_until(lambda: states.get(booking, {}).get('status') in TERMINAL, deadline)
        final = states.get(booking, {})
        outcome = final.get('status')
        if outcome not in TERMINAL:
            outcome = 'timeout'
            add('timeout', final, 'terminal_state_unobserved')
        return {'events': events, 'outcome': outcome, 'response': reply, 'final_state': final}
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


def submit_with_ledger(args, payload, request_id):
    scope = f'{args.environment}:{os.environ["ROS_DOMAIN_ID"]}:{args.ledger_scope}'
    with RequestLedger(args.ledger) as ledger:
        crash(args, 'before_register')
        if not ledger.register(request_id, payload, scope):
            return {'outcome': 'idempotency_conflict', 'events': [
                make_event(args, request_id, 'request_conflict',
                           reason='payload_or_deployment_scope_mismatch',
                           evidence_type='request_ledger')
            ]}
        crash(args, 'after_register')
        row = ledger.get(request_id)
        if row['phase'] == 'terminal':
            result = {'outcome': row['final_status'], 'events': [
                record_event(args, request_id, 'request_replay_cached', row)
            ]}
        else:
            result = send(args, payload, request_id, ledger)
        row = ledger.get(request_id)
        if row['phase'] == 'terminal':
            result['outcome'] = row['final_status']
        if row['response_json']:
            result.setdefault('response', json.loads(row['response_json']))
        if row['state_json']:
            result.setdefault('final_state', json.loads(row['state_json']))
        result['ledger'] = {
            key: row[key] for key in
            ('phase', 'booking_id', 'wire_request_id', 'final_status', 'error')
        }
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('waypoint', nargs='*')
    parser.add_argument('--fleet')
    parser.add_argument('--robot')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--cancel')
    mode.add_argument('--watch')
    parser.add_argument('--request-id', default=None)
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--reconcile', action='store_true', help='look for a correlated booking without publishing')
    parser.add_argument('--ledger-scope', help='stable identifier of the isolated RMF deployment')
    parser.add_argument('--test-drop-reply', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--test-crash', choices=CRASH_POINTS, help=argparse.SUPPRESS)
    parser.add_argument('--fake-action', choices=('success', 'failure', 'timeout'))
    parser.add_argument('--timeout', type=float, default=30)
    parser.add_argument('--environment', choices=('fake', 'isaac'))
    parser.add_argument('--send', action='store_true')
    parser.add_argument('--run-id', default=None)
    parser.add_argument('--scenario', default='manual')
    parser.add_argument('--source-sha')
    parser.add_argument('--robot-count', type=int)
    parser.add_argument('--schemas', type=Path,
                        default=Path('/opt/ros/jazzy/include/rmf_api_msgs/schemas'))
    args = parser.parse_args()
    if args.robot and not args.fleet:
        parser.error('--robot requires --fleet')
    if (args.cancel or args.watch) and (args.waypoint or args.robot or args.fleet or args.fake_action):
        parser.error('--cancel and --watch are exclusive with task creation')
    if not (args.cancel or args.watch) and (not args.waypoint or not all(args.waypoint)):
        parser.error('provide nonempty waypoint names')
    if not 0 < args.timeout < float('inf'):
        parser.error('--timeout must be positive and finite')
    if args.send and (
        not args.environment or os.getenv('ROS_DOMAIN_ID') != '153'
        or os.getenv('ROS_AUTOMATIC_DISCOVERY_RANGE') != 'LOCALHOST'
    ):
        parser.error('--send requires an explicit environment and dedicated localhost domain 153')
    if args.reconcile and not args.ledger:
        parser.error('--reconcile requires --ledger')
    if args.ledger and (not args.send or not args.request_id or not args.ledger_scope or args.cancel or args.watch):
        parser.error('--ledger requires --send, --request-id, --ledger-scope and a task creation request')
    if (args.test_crash or args.test_drop_reply) and (not args.ledger or args.environment != 'fake'):
        parser.error('crash injection requires a Fake ledger submission')
    if args.fake_action and args.environment == 'isaac':
        parser.error('fake actions are restricted to Fake')
    if args.watch:
        payload = None
    elif args.cancel:
        payload = {'type': 'cancel_task_request', 'task_id': args.cancel}
    else:
        payload = {'type': 'dispatch_task_request', 'request': compose(args.waypoint, args.fake_action)}
        if args.robot:
            payload.update(type='robot_task_request', fleet=args.fleet, robot=args.robot)
        elif args.fleet:
            payload['request']['fleet_name'] = args.fleet
    if payload is not None:
        validate(payload, schemas(args.schemas))
    request_id = args.request_id or str(uuid.uuid4())
    args.run_id = args.run_id or str(uuid.uuid4())
    if args.ledger:
        result = submit_with_ledger(args, payload, request_id)
    else:
        result = send(args, payload, request_id) if args.send else {'outcome': 'dry_run'}
    print(json.dumps({'request_id': request_id, 'request': payload, **result}, indent=2))
    expected = 'canceled' if args.cancel else 'completed'
    accepted = TERMINAL if args.watch else {expected}
    return 0 if result['outcome'] in accepted | {'dry_run'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
