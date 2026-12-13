"""명령 소유권: 관제 요청 원장에 '열려 있는' RMF 요청의 booking 만 실행한다.

원시 /task_api_requests 로 보낸 새 id 나 끝난 id 의 재전송은 MoveTo 를 만들지 못한다.
원장은 관제(협동3 repair_database 의 rmf_requests)가 쓰고 여기서는 읽기만 한다. 못 읽으면 거절한다.
직접 작업의 booking id 는 요청 id 와 같다 (Jazzy).
"""
import sqlite3
from pathlib import Path

QUERY = """
SELECT 1 FROM rmf_requests
WHERE wire_request_id=? AND robot_id=? AND released_at IS NULL AND submitted_at>=?
  AND (phase IN ('submitting','uncertain') OR (phase='accepted' AND booking_id=wire_request_id))
"""


def owned(db_path, task_id, robot_id, *, started_at):
    """Allow current Adapter submissions. An earlier session's open rows are recovery holds."""
    try:
        uri = f'{Path(db_path).resolve().as_uri()}?mode=ro'
        con = sqlite3.connect(uri, uri=True, timeout=0.5)
        try:
            row = con.execute(QUERY, (task_id, robot_id, started_at)).fetchone()
        finally:
            con.close()
    except (sqlite3.Error, OSError, ValueError) as error:
        return False, f'ledger_unreadable: {error}'
    return (True, '') if row else (False, 'not_owned_by_control')
