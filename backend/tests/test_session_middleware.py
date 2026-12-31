def test_health_does_not_set_session_cookie(client):
    response = client.get('/api/health')
    assert response.status_code == 200
    assert 'vault_session' not in response.cookies


def test_first_api_call_sets_cookie_and_second_reuses_it(client):
    first = client.get('/api/stats')
    assert first.status_code == 200
    token = first.cookies['vault_session']
    second = client.get('/api/stats')
    assert second.cookies.get('vault_session', token) == token
    assert client.cookies['vault_session'] == token
