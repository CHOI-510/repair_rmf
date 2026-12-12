import json
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/benchmark_bridge'))
from export_control_db import main  # noqa: E402


def database(path):
    con = sqlite3.connect(path)
    with con:
        con.executescript('''
          CREATE TABLE tasks (task_id TEXT, seq INT, workplace TEXT, state TEXT, requested_at REAL, finished_at REAL);
          CREATE TABLE task_steps (task_id TEXT, robot_id TEXT, started_at REAL);
          CREATE TABLE rmf_requests (request_id TEXT, task_id TEXT, robot_id TEXT, wire_request_id TEXT,
            booking_id TEXT, final_status TEXT, created_at REAL, submitted_at REAL, released_at REAL);
          INSERT INTO tasks VALUES ('T001', 1, 'lift_1', 'SUCCESS', 10, 30), ('T002', 2, 'lift_2', 'MOVING', 31, NULL);
          INSERT INTO task_steps VALUES ('T001', 'robot1', 12);
          INSERT INTO rmf_requests VALUES ('T001:robot1:a:0', 'T001', 'robot1', 'w1', 'w1', 'completed', 12, 13, 20),
            ('summon:robot1:b:0', '', 'robot1', 'w2', NULL, NULL, 40, 41, NULL);''')
    con.close()


def test_stored_facts_become_events_and_feed_the_benchmark(tmp_path):
    db, out = tmp_path / 'c.db', tmp_path / 'e.jsonl'
    database(db)
    main([str(db), '--out', str(out), '--run-id', 'r', '--scenario', 's', '--backend', 'rmf', '--source-sha', 'a+b'])
    events = [json.loads(line) for line in out.read_text().splitlines()]
    kinds = [(e['event_type'], e.get('task_id')) for e in events]
    assert kinds.count(('terminal', 'T001')) == 1 and ('terminal', 'T002') not in kinds
    assert ('assigned', 'T002') not in kinds                       # 실행 단계가 없으면 배정을 만들지 않는다
    open_summon = [e for e in events if e['request_id' if 'request_id' in e else 'event_type'] == 'summon:robot1:b:0']
    assert [e['event_type'] for e in open_summon] == ['request_attempt'] and 'task_id' not in open_summon[0]
    done = subprocess.run([sys.executable, str(ROOT / 'tools/l3/benchmark/benchmark.py'), str(out),
                           '--out', str(tmp_path / 'report')], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    metrics = json.loads((tmp_path / 'report/metrics.json').read_text())
    assert metrics['runs'][0]['metadata']['run_id'] == 'r'
