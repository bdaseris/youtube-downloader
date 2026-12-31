from uuid import uuid4

from ..db import connect


def create(token_hash):
    key = uuid4()
    with connect() as c:
        return c.execute(
            'INSERT INTO sessions(id, token_hash) VALUES (%s,%s) RETURNING id, created_at, last_seen_at',
            (key, token_hash),
        ).fetchone()


def get_by_hash(token_hash):
    with connect() as c:
        return c.execute(
            """SELECT id, created_at, last_seen_at FROM sessions
               WHERE token_hash=%s AND last_seen_at > now() - interval '7 days'""",
            (token_hash,),
        ).fetchone()


def touch(session_id):
    with connect() as c:
        c.execute('UPDATE sessions SET last_seen_at=now() WHERE id=%s', (session_id,))


def delete_stale():
    with connect() as c:
        rows = c.execute(
            "DELETE FROM sessions WHERE last_seen_at <= now() - interval '7 days' RETURNING id"
        ).fetchall()
    return len(rows)
