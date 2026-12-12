"""Run available contract checks and record the remaining live prerequisites."""
import json
import os
from pathlib import Path

from scenarios import Failed, rmf, run

COOP = Path('/coop')
RMF = Path('/rmf')
CONTROL = COOP / 'repair_control/repair_control'
BACKEND = CONTROL / 'rmf_backend.py'
ADAPTER = RMF / 'repair_rmf/adapter.py'
DB = COOP / 'repair_database/repair_database/db.py'
TEST = COOP / 'repair_control/test/test_rmf_backend.py'
GATES = {
    'D6': {'graph': (RMF / 'config/fake.graph.yaml', ('stock', 'tool_rack', 'lift_1_tray', 'waste'))},
    'D7': {'fleet': (RMF / 'config/fake2.fleet.yaml', ('robot1:', 'robot2:')),
           'adapter': (ADAPTER, ('RobotUnit',))},
    'D8': {'fleet': (RMF / 'config/fake2.fleet.yaml', ('robot2:',)),
           'transit gate': (CONTROL / 'reservations.py', ('self.transit -',))},
    'D9': {'lane ack': (ADAPTER, ('/repair_rmf/lane_ack', 'zone_lanes')),
           'authority': (CONTROL / 'reservations.py', ('/repair_rmf/zone_locks',))},
    'D10': {'dispatch': (ADAPTER, ("'dispatch'", 'accept_dispatched_tasks')),
            'durable requests': (DB, ('rmf_requests',)), 'fleet': (ADAPTER, ('RobotUnit',))},
    'D14': {'control emitter': (CONTROL / 'control_node.py', ('benchmark_events',)),
            'adapter emitter': (ADAPTER, ('benchmark_events',)),
            'benchmark tools': (RMF / 'tools/l3/benchmark/DATA_SCHEMA.md', ())},
    'D15': {'relay': (RMF / 'repair_rmf/task_state_relay.py', ('/repair_rmf/task_states',)),
            'live monitor': (RMF / 'tools/visualization/serve.py', ())},
}


def prepare(case, out, requirement):
    checks = {}
    for key, (path, tokens) in GATES.get(case, {}).items():
        source = path.read_text().replace('"', "'") if path.is_file() else ''
        checks[key] = {'path': str(path), 'present': path.is_file(),
                       'missing_markers': [token for token in tokens if token not in source]}
    (out / 'prerequisites.json').write_text(json.dumps(checks, indent=2) + '\n')
    suffix = ''
    if case == 'D9' and TEST.is_file():
        run(out, 'backend-unit', 'python3', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', TEST,
            env=dict(os.environ, REPAIR_CONFIG_DIR=str(COOP / 'repair_common/config')))
        suffix = ' / RMF backend 단위 회귀 PASS'
    if case in ('D14', 'D15'):
        tests = RMF / ('tools/l3/benchmark/tests' if case == 'D14' else 'tools/visualization/tests')
        if any(tests.glob('test_*.py')):
            run(out, 'tool-unit', 'python3', '-m', 'unittest', 'discover', '-s', tests, cwd=tests.parent)
            suffix = ' / 독립 도구 단위 시험 PASS'
    missing = [name for name, check in checks.items() if not check['present'] or check['missing_markers']]
    if not missing and case == 'D14':
        run(out, 'live', 'python3', '/qa/live.py', 'benchmark', out, limit=235)
        run(out, 'benchmark', 'python3', RMF / 'tools/l3/benchmark/benchmark.py',
            out / 'events.jsonl', '--out', out / 'metrics')
        return None
    if not missing and case == 'D15':
        run(out, 'live', 'python3', '/qa/live.py', 'dashboard', out, limit=235)
        return None
    if missing:
        suffix += ' / 누락 후보: ' + ', '.join(missing)
    return requirement + suffix


def ledger_checks(case, out):
    unit = COOP / 'repair_control/test/test_rmf_ledger.py'
    table = DB.is_file() and 'CREATE TABLE IF NOT EXISTS rmf_requests' in DB.read_text()
    restart = (RMF / 'tests/control_restart_e2e.py').is_file()
    (out / 'prerequisites.json').write_text(json.dumps({
        'request_table_marker': table, 'ledger_tests': unit.is_file(), 'restart_harness': restart,
    }, indent=2) + '\n')
    evidence = []
    if table and unit.is_file():
        run(out, 'ledger-unit', 'python3', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', unit,
            env=dict(os.environ, REPAIR_CONFIG_DIR=str(COOP / 'repair_common/config')))
        evidence.append('원장 단위 시험 PASS')
    if case == 'D11' and table and restart:
        log = rmf(out, 'restart', 'control_restart_e2e', out / 'live')
        if log.count('PASS restart:') != 3:
            raise Failed('D11/restart.log: crash 후 취소·격리 유지·정지 후 해제 근거 부족')
        evidence.append('이동 중 관제 SIGKILL·재시작 live PASS')
    remaining = ('저장 전후 세 crash window 및 relay/RMF 재시작 전체 live 미검증'
                 if case == 'D11' else '동일 key 재전송 및 terminal 이후 중복 live 미검증')
    status = 'PARTIAL' if case == 'D11' and table and restart else 'BLOCKED'
    return status, ' / '.join([*evidence, remaining])


def multi_robot_checks(out):
    requirement = '로봇별 offline·관제 개별 취소 영향 분리 미검증'
    if not (RMF / 'tests/multi_robot_e2e.py').is_file():
        return 'BLOCKED', prepare('D7', out, requirement)
    trace = out / 'move-senders.jsonl'
    env = dict(os.environ, QA_MOVE_TO_SENDS=str(trace),
               PYTHONPATH='/qa/action_trace:' + os.environ.get('PYTHONPATH', ''))
    log = rmf(out, 'multi', 'multi_robot_e2e', out / 'live', env=env)
    if log.count('PASS multi ') != 4 or not trace.is_file():
        raise Failed('D7/multi.log: 순차 이동·동시 이동 차단·정지·재개 근거 부족')
    requests = [json.loads(line) for line in trace.read_text().splitlines()]
    if ({event['action'] for event in requests} != {'/robot1/move_to', '/robot2/move_to'}
            or {event['node'] for event in requests} != {'/repair_rmf_bridge'}):
        raise Failed('D7/move-senders.jsonl: 로봇별 MoveTo 송신자 불일치')
    return 'PARTIAL', '두 로봇 순차 이동 PASS / 우회 요청 차단·동시 goal 없음·정지·재개 / ' + requirement
