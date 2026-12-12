"""Phase D scenario registry and serial container execution."""
import json
import os
from pathlib import Path
import subprocess
import sqlite3
import sys
import time

SCENARIOS = {
    'D1': ('FSM 전체 사이클', ''),
    'D2': ('FSM/RMF 단일 이동 및 비상정지', ''),
    'D3': ('sim time / TF / odom / pause', ''),
    'D4': ('Fleet 단일 장애', '관제 없이 실행하는 본체 Fleet 단독 시험'),
    'D5': ('관제 작업 취소', '작업 경로와 취소 중 예약 관측 필요'),
    'D6': ('RMF 전체 작업 사이클', '작업 지점 graph 및 waypoint 매핑 필요'),
    'D7': ('다중 로봇 이동·취소·offline', '두 본체 로봇 등록 및 독립 상태 관측 필요'),
    'D8': ('교통 협상', '동시 이동 게이트와 crossing 간격·협상 근거 필요'),
    'D9': ('Lane Closure / 인터락', '실측 zone-lane 매핑 및 ack·진입 관측 필요'),
    'D10': ('Dispatch / Compose', '중복 방지, 다중 Fleet, 장비 executor 필요'),
    'D11': ('Crash recovery', '요청 저장소와 3개 crash window 주입점 필요'),
    'D12': ('중복 요청', '동일 key 재전송·다른 payload 거절을 증명할 본체 fixture 필요'),
    'D13': ('FSM/RMF 명령 소유권', 'action 송신자 및 세대별 배타성 관측 필요'),
    'D14': ('Benchmark 연결', '실행 중 이벤트 상관 ID와 요청당 terminal 하나를 검증할 fixture 필요'),
    'D15': ('Dashboard 연결', '본체 booking·pose freshness와 HTTP 응답을 대조할 fixture 필요'),
}
OUT = Path('/out')


class Failed(Exception):
    pass


class Blocked(Exception):
    pass


def run(out, label, *cmd, limit=420, env=None, cwd=None):
    log = out / (label + '.log')
    started = time.monotonic()
    with log.open('w') as stream:
        code = subprocess.run(['timeout', '--kill-after=15', str(limit), *map(str, cmd)],
                              stdout=stream, stderr=subprocess.STDOUT, env=env, cwd=cwd).returncode
    with (out / 'commands.jsonl').open('a') as stream:
        stream.write(json.dumps({'check': label, 'exit_code': code, 'timeout_seconds': limit,
                                 'duration_seconds': round(time.monotonic() - started, 3),
                                 'log': log.name}) + '\n')
    if code:
        raise Failed(f'{log.relative_to(OUT)} exit={code}')
    return log.read_text()


def rmf(out, label, script, *args, env=None):
    if not (Path('/tmp/e2e/rmf/tests') / (script + '.py')).is_file():
        raise Blocked(f'누락된 본체 검증기 {script}')
    return run(out, label, 'python3', str(Path('/tmp/e2e/rmf/tests') / (script + '.py')), *args, env=env)


def regression(case, out):
    if case == 'D1':
        with (out / 'reservations.log').open('w') as log:
            observer = subprocess.Popen(
                ['python3', '/qa/live.py', 'smoke', str(out)], stdout=log, stderr=subprocess.STDOUT
            )
            try:
                run(out, 'smoke', 'bash', '/coop/test.sh', '--smoke',
                    env=dict(os.environ, REPAIR_SMOKE_DIR=str(out), PYTEST_ADDOPTS='-p no:cacheprovider'))
                if observer.wait(timeout=12):
                    raise Failed('D1/reservations.log: expected charger reservations')
            except subprocess.TimeoutExpired as exc:
                raise Failed('D1: reservation observer timed out') from exc
            finally:
                if observer.poll() is None:
                    observer.terminate()
                    observer.wait(timeout=10)
        launch_log = (out / 'repair_smoke_launch.log').read_text()
        if 'process has died' in launch_log or 'process has finished cleanly' not in launch_log:
            raise Failed('D1: inspect launch shutdown in repair_smoke_launch.log')
        with sqlite3.connect(f'file:{out}/repair_fake.db?mode=ro', uri=True) as db:
            states = db.execute('SELECT task_id, state FROM tasks ORDER BY task_id').fetchall()
        if states != [('T001', 'SUCCESS')]:
            raise Failed(f'예상한 단일 SUCCESS와 불일치: {states}')
        return 'T001 SUCCESS, SQLite 및 충전소 외 예약 해제'
    if case == 'D2':
        ownership(out)
        return 'fsm/rmf 8 checks, pose / MoveTo / RMF booking terminal'
    if case == 'D3':
        rmf(out, 'sim_tf', 'sim_tf_e2e', out)
        return 'Fake clock·TF·odom, 이동·취소·stale·복구'
    log = rmf(out, 'fleet', 'poc1_e2e', '--case', 'all', '--evidence', out)
    if log.count('all three launch processes exited cleanly') != 5:
        raise Failed('D4/fleet.log: 다섯 사례의 정상 종료 근거 부족')
    return SCENARIOS[case][1] + ' PASS, 성공·취소·실패·timeout·stale 및 종료 확인'


def ownership(out):
    for backend, expected in (('fsm', '/control_node'), ('rmf', '/repair_rmf_bridge')):
        trace = out / (backend + '-senders.jsonl')
        env = dict(os.environ, QA_MOVE_TO_SENDS=str(trace),
                   PYTHONPATH='/qa/action_trace:' + os.environ.get('PYTHONPATH', ''))
        log = rmf(out, backend, 'control_backend_e2e', backend, out / backend, env=env)
        if log.count(f'PASS {backend} ') != 4:
            raise Failed(f'{backend}: 이동 2회·정지·재개 증거 부족')
        actual = [json.loads(line)['node'] for line in trace.read_text().splitlines()] if trace.exists() else []
        if actual != [expected] * 4:
            raise Failed(f'{backend}: MoveTo 송신자 또는 goal 수 불일치: {actual}')


def execute(case):
    out = OUT / case
    out.mkdir()
    name, requirement = SCENARIOS[case]
    status = 'PASS'
    evidence = case + '/'
    try:
        if case in ('D1', 'D2', 'D3', 'D4'):
            detail = regression(case, out)
        elif case == 'D5':
            run(out, 'cancel', 'python3', '/qa/live.py', 'cancel', out, limit=210)
            detail = '관제 취소 / MoveTo 및 booking 취소 / 목적지 예약 해제 / 충전소 복귀'
        elif case == 'D7':
            from gates import multi_robot_checks

            status, detail = multi_robot_checks(out)
        elif case in ('D11', 'D12'):
            from gates import ledger_checks

            status, detail = ledger_checks(case, out)
        elif case == 'D13':
            trace = OUT / 'D2' / 'rmf-senders.jsonl'
            previous = OUT / 'scenario-results.jsonl'
            d2_pass = previous.is_file() and any(
                item['id'] == 'D2' and item['status'] == 'PASS'
                for item in map(json.loads, previous.read_text().splitlines())
            )
            if d2_pass and trace.is_file():
                evidence = 'D2/'
            else:
                ownership(out)
            detail = '단일 로봇 양쪽 모드 실제 MoveTo 송신자·4개 goal 확인 / 세대별·혼합 backend 소유권 미검증'
            multi = OUT / 'D7' / 'move-senders.jsonl'
            if multi.exists() and previous.is_file() and any(
                item['id'] == 'D7' and item['status'] == 'PARTIAL'
                for item in map(json.loads, previous.read_text().splitlines())
            ):
                detail += ' / D7의 두 로봇 RMF 송신자 확인'
            status = 'PARTIAL'
        else:
            from gates import prepare

            detail = prepare(case, out, requirement)
            if detail is None:
                detail = {'D14': '실제 요청·booking·activity·MoveTo UUID 및 단일 terminal',
                          'D15': '실제 취소 booking 및 Fake pose freshness HTTP 대조'}[case]
            else:
                status = 'BLOCKED'
    except Blocked as exc:
        status, detail = 'BLOCKED', str(exc)
    except (Failed, OSError, ValueError, sqlite3.Error) as exc:
        status, detail = 'FAIL', str(exc)
    return dict(id=case, name=name, status=status, detail=detail, evidence=evidence)


if __name__ == '__main__':
    for scenario in sys.argv[1:]:
        result = execute(scenario)
        print(json.dumps(result, ensure_ascii=False), flush=True)
        with (OUT / 'scenario-results.jsonl').open('a') as stream:
            stream.write(json.dumps(result, ensure_ascii=False) + '\n')
