from app.config import DEFAULT_RESERVE_BYTES, MIGRATIONS
from app.db import connect


def test_sessions_table_and_download_columns():
    with connect() as c:
        sessions = c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='sessions'"
        ).fetchall()
        downloads = c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='downloads'"
        ).fetchall()
        status = c.execute(
            "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname='downloads_status_check'"
        ).fetchone()
    assert {row['column_name'] for row in sessions} >= {'id', 'token_hash', 'created_at', 'last_seen_at'}
    assert {row['column_name'] for row in downloads} >= {'session_id', 'client_ip', 'expires_at', 'reserved_bytes'}
    assert 'expired' in status['def']


def test_backfill_reserves_inflight_jobs(make_job):
    key = make_job()
    with connect() as c:
        c.execute('UPDATE downloads SET reserved_bytes=0 WHERE id=%s', (key,))
        c.execute((MIGRATIONS / '004_reserved_bytes_backfill.sql').read_text())
        reserved = c.execute('SELECT reserved_bytes FROM downloads WHERE id=%s', (key,)).fetchone()
    assert reserved['reserved_bytes'] == DEFAULT_RESERVE_BYTES
