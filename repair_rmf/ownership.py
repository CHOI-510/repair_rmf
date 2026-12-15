"""명령 소유권: 관제 요청 원장에 '열려 있는' RMF 요청의 booking 만 실행한다.

원시 /task_api_requests 로 보낸 새 id 나 끝난 id 의 재전송은 MoveTo 를 만들지 못한다.
관제가 예약을 쓰며 Adapter는 읽기 전용으로 검사한다. 선택적 direct 모드는 단일 grant를 소비한다.
직접 작업의 booking id 는 요청 id 와 같다 (Jazzy).
"""
import json
import math
import sqlite3
import time
from pathlib import Path

QUERY = """
SELECT 1 FROM rmf_requests
WHERE wire_request_id=? AND robot_id=? AND released_at IS NULL AND submitted_at>=?
  AND (phase IN ('submitting','uncertain') OR (phase='accepted' AND booking_id=wire_request_id))
"""


# L3-B: 관제가 robot 미정('*')으로 보낸 dispatch_task_request. booking id 는 Dispatcher 가 만든다
# (compose.dispatch-N ≠ 요청 id) → 관제가 응답에서 기록한 booking_id 로 찾고, 배정 전('*')이거나 이 로봇일 때만.
DISPATCH_QUERY = """
SELECT 1 FROM rmf_requests
WHERE booking_id=? AND robot_id IN (?, '*') AND phase='accepted' AND released_at IS NULL AND submitted_at>=?
"""


def owned(db_path, task_id, robot_id, *, started_at):
    """Allow current Adapter submissions. An earlier session's open rows are recovery holds."""
    try:
        uri = f'{Path(db_path).resolve().as_uri()}?mode=ro'
        con = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            row = (con.execute(QUERY, (task_id, robot_id, started_at)).fetchone()
                   or con.execute(DISPATCH_QUERY, (task_id, robot_id, started_at)).fetchone())
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError) as error:
        return False, f'ledger_unreadable: {error}'
    return (True, '') if row else (False, 'not_owned_by_control')


def final_destination(db_path, task_id, robot_id, *, started_at):
    """원장의 최종 목적지 이름. 못 찾거나 읽을 수 없으면 None."""
    try:
        uri = f'{Path(db_path).resolve().as_uri()}?mode=ro'
        con = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            row = con.execute(
                "SELECT destination FROM rmf_requests WHERE (wire_request_id=? OR booking_id=?) "
                "AND robot_id IN (?, '*') AND released_at IS NULL AND submitted_at>=?",
                (task_id, task_id, robot_id, started_at)).fetchone()
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError):
        return None
    return row[0] if row and row[0] else None


def consume_move_permit(db_path, task_id, robot_id, started_at, pose, target, partitioned):
    """Atomically authorize one physical goal for a Direct booking."""
    try:
        uri = f'{Path(db_path).resolve().as_uri()}?mode=rw'
        con = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            con.execute('PRAGMA synchronous=FULL')
            with con:
                con.execute('BEGIN IMMEDIATE')
                if con.execute(QUERY, (task_id, robot_id, started_at)).fetchone() is None:
                    return False, 'not_owned_by_control'
                permit = con.execute(
                    'SELECT x,y,bounds_json,consumed_at FROM rmf_execution_grants '
                    'WHERE wire_request_id=?', (task_id,)).fetchone()
                if permit is None or permit[3] is not None:
                    return False, 'no_unused_move_permit'
                if not all(math.isfinite(value) for value in (*permit[:2], *target[:2])):
                    return False, 'invalid_move_permit'
                if math.dist(permit[:2], target[:2]) > 0.05:
                    return False, 'unexpected_move_target'
                if partitioned:
                    box = json.loads(permit[2])
                    if (not isinstance(box, list) or len(box) != 4
                            or not all(math.isfinite(value) for value in box) or pose is None
                            or not all(box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]
                                       for point in (pose, target))):
                        return False, 'outside_move_partition'
                con.execute('UPDATE rmf_execution_grants SET consumed_at=? WHERE wire_request_id=?',
                            (time.time(), task_id))
                return True, ''
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return False, 'invalid_move_permit'
