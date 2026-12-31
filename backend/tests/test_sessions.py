from datetime import datetime, timedelta, timezone

from app.db import connect
from app.services.sessions import hash_token, issue, resolve


def test_issue_stores_only_the_hash():
    token, session = issue()
    with connect() as c:
        row = c.execute('SELECT token_hash FROM sessions WHERE id=%s', (session['id'],)).fetchone()
    assert row['token_hash'] == hash_token(token)
    assert token.encode() not in row['token_hash']


def test_resolve_reuses_valid_token():
    token, session = issue()
    again, resolved, created = resolve(token)
    assert created is False
    assert again == token
    assert resolved['id'] == session['id']


def test_resolve_replaces_stale_session():
    token, session = issue()
    with connect() as c:
        c.execute(
            "UPDATE sessions SET last_seen_at=%s WHERE id=%s",
            (datetime.now(timezone.utc) - timedelta(days=8), session['id']),
        )
    new_token, resolved, created = resolve(token)
    assert created is True
    assert new_token != token
    assert resolved['id'] != session['id']
