from fastapi.testclient import TestClient

from app.config import DEFAULT_RESERVE_BYTES
from app.db import connect
from app.main import app
from app.repositories import jobs

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def reserved_bytes(key):
    with connect() as c:
        return c.execute('SELECT reserved_bytes FROM downloads WHERE id=%s', (key,)).fetchone()['reserved_bytes']


def test_create_returns_507_when_quota_is_full(monkeypatch):
    monkeypatch.setattr('app.services.quota.STORAGE_QUOTA_BYTES', 10)
    monkeypatch.setattr('app.config.STORAGE_QUOTA_BYTES', 10)
    client = TestClient(app)
    response = client.post('/api/jobs', json=BODY)
    assert response.status_code == 507
    assert response.json()['detail'] == 'Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.'


def test_retry_restores_reserved_bytes(make_job):
    key = make_job()
    jobs.fail(key, 'falhou')
    assert reserved_bytes(key) == 0
    jobs.retry(key)
    assert jobs.get(key)['status'] == 'queued'
    assert reserved_bytes(key) == DEFAULT_RESERVE_BYTES
