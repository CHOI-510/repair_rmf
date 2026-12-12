"""Durable, single-publication claim for one logical RMF deployment."""
import hashlib
import json
import sqlite3
import time
import uuid

TERMINAL = {'completed', 'canceled', 'killed', 'failed'}


class RequestLedger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
              request_id TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
              request_type TEXT NOT NULL, scope TEXT NOT NULL,
              wire_request_id TEXT NOT NULL UNIQUE,
              created_at REAL NOT NULL, submitted_at REAL, updated_at REAL NOT NULL,
              phase TEXT NOT NULL, booking_id TEXT, final_status TEXT,
              response_json TEXT, state_json TEXT, error TEXT
            )
        """)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def get(self, key):
        return dict(self.db.execute(
            'SELECT * FROM requests WHERE request_id=?', (key,)
        ).fetchone())

    def register(self, key, payload, scope):
        canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False)
        digest = hashlib.sha256(canonical.encode()).hexdigest()
        now = time.time()
        with self.db:
            self.db.execute("""
                INSERT INTO requests (request_id, payload_hash, request_type, scope,
                                      wire_request_id, created_at, updated_at, phase)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'new')
                ON CONFLICT(request_id) DO NOTHING
            """, (key, digest, payload['type'], scope, str(uuid.uuid4()), now, now))
        row = self.get(key)
        return row['payload_hash'] == digest and row['scope'] == scope

    def claim(self, key):
        now = time.time()
        with self.db:
            changed = self.db.execute("""
                UPDATE requests SET phase='submitting', submitted_at=?, updated_at=?,
                                    error='submission_in_doubt'
                WHERE request_id=? AND phase='new'
            """, (now, now, key)).rowcount
        return changed == 1

    def uncertain(self, key, reason):
        with self.db:
            self.db.execute("""
                UPDATE requests SET phase='uncertain', error=?, updated_at=?
                WHERE request_id=? AND phase IN ('submitting', 'uncertain')
            """, (reason, time.time(), key))

    def acknowledge(self, key, reply):
        state = reply.get('state') or {}
        booking = (state.get('booking') or {}).get('id')
        if reply.get('success') is False:
            phase, booking, final, error = 'terminal', None, 'rejected', 'rmf_rejected'
        elif reply.get('success') is True and booking:
            phase, final, error = 'accepted', None, None
        else:
            self.uncertain(key, 'missing_booking_or_ambiguous_response')
            return
        with self.db:
            self.db.execute("""
                UPDATE requests SET phase=?, booking_id=?, final_status=?, error=?,
                                    response_json=?, state_json=?, updated_at=?
                WHERE request_id=? AND phase IN ('submitting', 'uncertain')
            """, (phase, booking, final, error, json.dumps(reply), json.dumps(state),
                  time.time(), key))

    def recover(self, key, state):
        booking = state['booking']['id']
        with self.db:
            changed = self.db.execute("""
                UPDATE requests SET phase='accepted', booking_id=?, error=NULL, updated_at=?
                WHERE request_id=? AND booking_id IS NULL
                  AND phase IN ('submitting','uncertain')
            """, (booking, time.time(), key)).rowcount
        if changed:
            self.observe(key, state)
        return changed == 1

    def observe(self, key, state):
        booking = (state.get('booking') or {}).get('id')
        status = state.get('status')
        if not booking or not status:
            return
        final = status if status in TERMINAL else None
        phase = 'terminal' if final else 'executing' if status == 'underway' else 'accepted'
        with self.db:
            self.db.execute("""
                UPDATE requests SET
                    phase=CASE WHEN phase='executing' AND ?='accepted' THEN phase ELSE ? END,
                    final_status=?, state_json=?, updated_at=?
                WHERE request_id=? AND booking_id=? AND phase IN ('accepted','executing')
            """, (phase, phase, final, json.dumps(state), time.time(), key, booking))
