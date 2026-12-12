#!/usr/bin/env python3
"""관제 DB(읽기 전용) → Benchmark 이벤트 v1 JSONL.

관제 코드를 건드리지 않고 저장된 사실만 옮긴다. 저장돼 있지 않은 시각 · 상태는 만들지 않는다.
  task_id = 관제 작업 (T001), request_id = 이동 1회의 원장 키, backend_task_id = RMF booking
소환(작업 없음)의 이동은 작업 이벤트가 아니라 request_attempt / rmf_released 참고 이벤트로만 남는다.

사용: export_control_db.py control.db --out events.jsonl --run-id R --scenario S --backend rmf \
        --source-sha <협동3>+<repair_rmf> [--environment fake --evidence fake_e2e --robots 1]
그다음: python3 tools/l3/benchmark/benchmark.py events.jsonl --out <dir>
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'benchmark_instrumentation'))
from instrumentation import ClockSnapshot, create_event  # noqa: E402

TERMINAL = {'SUCCESS': 'success', 'FAILED': 'failure', 'CANCELED': 'canceled'}


def rows(con, sql, args=()):
    try:
        return [dict(r) for r in con.execute(sql, args)]
    except sqlite3.OperationalError as error:      # 구버전 DB 에 없는 표
        if 'no such table' in str(error):
            return []
        raise


def events(db_path, metadata):
    con = sqlite3.connect(f'{Path(db_path).resolve().as_uri()}?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    out = []

    def add(kind, at, key, **fields):
        if at is None:
            return
        clock = ClockSnapshot(timestamp=at, clock_type='wall', clock_epoch=0, monotonic_time_s=at, wall_time_s=at)
        fields = {k: v for k, v in fields.items() if v not in (None, '')}
        out.append(create_event(metadata, kind, clock=clock, event_id=f'{kind}:{key}', **fields))

    try:
        for task in rows(con, 'SELECT * FROM tasks ORDER BY seq'):
            tid = task['task_id']
            add('request', task['requested_at'], tid, task_id=tid, workplace=task['workplace'])
            steps = rows(con, 'SELECT robot_id, MIN(started_at) AS at FROM task_steps WHERE task_id=? '
                              'GROUP BY robot_id ORDER BY at', (tid,))
            for step in steps:                     # 실제로 단계를 실행한 로봇만 배정으로 본다
                add('assigned', step['at'], f"{tid}:{step['robot_id']}", task_id=tid, robot_id=step['robot_id'])
            if steps:
                add('start', steps[0]['at'], tid, task_id=tid, robot_id=steps[0]['robot_id'])
            if task['state'] in TERMINAL:
                add('terminal', task['finished_at'], tid, task_id=tid, status=TERMINAL[task['state']],
                    robot_id=steps[0]['robot_id'] if len(steps) == 1 else None)
        for req in rows(con, 'SELECT * FROM rmf_requests ORDER BY created_at'):
            ids = {'request_id': req['request_id'], 'task_id': req.get('task_id'), 'robot_id': req['robot_id'],
                   'backend_task_id': req['booking_id']}
            add('request_attempt', req['submitted_at'], req['wire_request_id'], **ids)
            add('rmf_released', req['released_at'], req['wire_request_id'], rmf_result=req['final_status'], **ids)
    finally:
        con.close()
    return sorted(out, key=lambda e: e['timestamp'])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument('db')
    p.add_argument('--out', required=True)
    p.add_argument('--run-id', required=True)
    p.add_argument('--scenario', required=True)
    p.add_argument('--backend', required=True, choices=['fsm', 'rmf'])
    p.add_argument('--source-sha', required=True)
    p.add_argument('--config-id', default='default')
    p.add_argument('--environment', default='fake')
    p.add_argument('--evidence', default='fake_e2e')
    p.add_argument('--robots', type=int, default=1)
    a = p.parse_args(argv)
    metadata = {'run_id': a.run_id, 'scenario_id': a.scenario, 'backend': a.backend, 'environment': a.environment,
                'evidence_type': a.evidence, 'source_sha': a.source_sha, 'config_id': a.config_id,
                'robot_count': a.robots}
    found = events(a.db, metadata)
    Path(a.out).write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in found))
    print(f'{len(found)} events → {a.out}')


if __name__ == '__main__':
    main()
