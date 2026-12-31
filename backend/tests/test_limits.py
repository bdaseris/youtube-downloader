from fastapi.testclient import TestClient

from app.main import app
from app.repositories import jobs

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def test_session_limit_is_20_and_retry_does_not_count():
    client = TestClient(app)
    ids = [client.post('/api/jobs', json=BODY).json()['id'] for _ in range(20)]
    blocked = client.post('/api/jobs', json=BODY)
    assert blocked.status_code == 429
    assert blocked.json()['detail'] == 'Limite de 20 downloads a cada 24 horas atingido'
    jobs.fail(ids[0], 'falhou')
    assert client.post(f'/api/jobs/{ids[0]}/retry').status_code == 202
    assert client.post('/api/jobs', json=BODY).status_code == 429


def test_ip_limit_is_40_across_sessions():
    clients = [TestClient(app) for _ in range(41)]
    for client in clients[:40]:
        assert client.post('/api/jobs', json=BODY).status_code == 202
    blocked = clients[40].post('/api/jobs', json=BODY)
    assert blocked.status_code == 429
    assert blocked.json()['detail'] == 'Limite de downloads deste endereço a cada 24 horas atingido'
