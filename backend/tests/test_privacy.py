from fastapi.testclient import TestClient

from app.main import app

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def test_lists_are_private_to_the_session():
    owner, stranger = TestClient(app), TestClient(app)
    key = owner.post('/api/jobs', json=BODY).json()['id']
    assert owner.get('/api/jobs').json()[0]['id'] == key
    assert stranger.get('/api/jobs').json() == []
    assert stranger.get(f'/api/jobs/{key}').status_code == 404
    assert stranger.post(f'/api/jobs/{key}/cancel').status_code == 404
    assert 'session_id' not in owner.get(f'/api/jobs/{key}').json()
    assert 'client_ip' not in owner.get(f'/api/jobs/{key}').json()


from app.db import connect
from app.repositories import jobs as jobs_repo


def finish(key, folder, name='video.mp4', content=b'0123456789', subtitles=()):
    folder(key).mkdir()
    (folder(key) / name).write_bytes(content)
    (folder(key) / 'thumbnail.jpg').write_bytes(b'jpg')
    for code in subtitles:
        (folder(key) / f'subtitle.{code}.vtt').write_text('WEBVTT\n')
    jobs_repo.finish(key, name, len(content), True, list(subtitles), 'Concluído')


def test_stranger_cannot_read_files(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder, subtitles=['pt'])
    for path in (f'/api/jobs/{key}/file', f'/api/jobs/{key}/stream',
                 f'/api/jobs/{key}/thumbnail', f'/api/jobs/{key}/subtitles/pt'):
        assert owner.get(path).status_code == 200
        assert stranger.get(path).status_code == 404


def test_expired_job_files_return_404(folder):
    owner = TestClient(app)
    owner.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder, subtitles=['pt'])
    with connect() as c:
        c.execute("UPDATE downloads SET status='expired' WHERE id=%s", (key,))
    for path in (f'/api/jobs/{key}/file', f'/api/jobs/{key}/stream',
                 f'/api/jobs/{key}/thumbnail', f'/api/jobs/{key}/subtitles/pt'):
        assert owner.get(path).status_code == 404


def test_stats_bytes_are_private(folder):
    owner, stranger = TestClient(app), TestClient(app)
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert owner.get('/api/stats').json()['bytes'] == 10
    assert stranger.get('/api/stats').json()['bytes'] == 0
    assert stranger.get('/api/stats').json()['quota']['used_bytes'] >= 10
