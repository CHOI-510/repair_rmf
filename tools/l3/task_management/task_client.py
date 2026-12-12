#!/usr/bin/env python3
"""Jazzy RMF task API client, dry-run by default."""
import argparse
import json
import os
from pathlib import Path
import time
import uuid

TERMINAL = {'completed', 'canceled', 'killed', 'failed'}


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


def send(args, payload, request_id):
    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from rmf_task_msgs.msg import ApiRequest, ApiResponse
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node('l3_task_' + uuid.uuid4().hex[:12])
    qos = QoSProfile(depth=10, durability=DurabilityPolicy.TRANSIENT_LOCAL)
    responses, states, events = {}, {}, []
    booking = args.cancel or args.watch

    def add(event_type, state=None, reason=None):
        state = state or {}
        assigned = state.get('assigned_to') or {}
        events.append({
            'schema_version': 1, 'run_id': args.run_id, 'scenario_id': args.scenario,
            'backend': 'rmf', 'environment': args.environment,
            'evidence_type': 'rmf_core', 'source_sha': args.source_sha,
            'robot_count': args.robot_count, 'event_type': event_type,
            'timestamp': time.time(), 'clock_type': 'unix_wall_seconds',
            'request_id': request_id, 'task_id': state.get('booking', {}).get('id', booking),
            'fleet_id': assigned.get('group'), 'robot_id': assigned.get('name'),
            'activity_id': None, 'goal_uuid': None, 'status': state.get('status'),
            'failure_reason': reason, 'rmf_state': state or None,
        })

    def response(msg):
        if msg.request_id == request_id:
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
        if args.watch:
            wait_until(lambda: states.get(booking, {}).get('status') in TERMINAL, deadline)
            final = states.get(booking, {})
            return {'events': events, 'outcome': final.get('status', 'timeout'), 'final_state': final}
        if not wait_until(lambda: pub.get_subscription_count() > 0, deadline):
            add('timeout', reason='no_request_subscriber')
            return {'events': events, 'outcome': 'timeout'}
        pub.publish(ApiRequest(request_id=request_id, json_msg=json.dumps(payload)))
        add('request_sent')
        if not wait_until(lambda: request_id in responses, deadline):
            add('timeout', reason='no_api_response')
            return {'events': events, 'outcome': 'timeout'}
        reply = responses[request_id]
        if reply.get('success') is not True:
            add('request_rejected', reason=reply.get('errors'))
            return {'events': events, 'outcome': 'rejected', 'response': reply}
        state = reply.get('state') or {}
        booking = booking or state.get('booking', {}).get('id')
        add('request_acknowledged', state)
        if not booking:
            return {'events': events, 'outcome': 'missing_booking', 'response': reply}
        if booking not in states and state:
            states[booking] = state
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('waypoint', nargs='*')
    parser.add_argument('--fleet')
    parser.add_argument('--robot')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--cancel')
    mode.add_argument('--watch')
    parser.add_argument('--request-id', default=None)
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
    result = send(args, payload, request_id) if args.send else {'outcome': 'dry_run'}
    print(json.dumps({'request_id': request_id, 'request': payload, **result}, indent=2))
    expected = 'canceled' if args.cancel else 'completed'
    accepted = TERMINAL if args.watch else {expected}
    return 0 if result['outcome'] in accepted | {'dry_run'} else 1


if __name__ == '__main__':
    raise SystemExit(main())
