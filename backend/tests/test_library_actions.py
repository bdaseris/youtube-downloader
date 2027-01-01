import io
import zipfile

from fastapi.testclient import TestClient

from app.main import app
from app.repositories import jobs as jobs_repo

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def finish(key, folder, name='video.mp4', content=b'0123456789', title='Aurora'):
    folder(key).mkdir()
    (folder(key) / name).write_bytes(content)
    (folder(key) / 'thumbnail.jpg').write_bytes(b'jpg')
    jobs_repo.finish(key, name, len(content), True, [], 'Concluído')
    jobs_repo.set_metadata(key, {'title': title})


def test_ids_returns_filtered_session_jobs(client, make_job, folder):
    first = make_job()
    second = make_job(video='bbbbbbbbbbb')
    finish(first, folder, title='Aurora')
    finish(second, folder, content=b'01234567890123456789', title='Outro')
    data = client.get('/api/jobs/ids', params={'status': 'done', 'q': 'Aurora'}).json()
    assert data['ids'] == [str(first)]
    assert data['bytes'] == 10


def test_ids_skip_queued_jobs(client, make_job, folder):
    done = make_job()
    make_job(video='bbbbbbbbbbb')
    finish(done, folder)
    data = client.get('/api/jobs/ids').json()
    assert data['ids'] == [str(done)]
    assert data['bytes'] == 10


def test_ids_are_private(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.get('/api/jobs/ids', params={'status': 'done'}).json() == {'ids': [], 'bytes': 0}


def test_delete_removes_files_rows_and_quota(client, make_job, folder):
    key = make_job()
    finish(key, folder)
    assert client.get('/api/stats').json()['bytes'] == 10
    response = client.post('/api/jobs/delete', json={'ids': [str(key)]})
    assert response.status_code == 200
    assert response.json() == {'deleted': 1}
    assert not folder(key).exists()
    assert client.get('/api/jobs').json() == []
    assert client.get('/api/stats').json()['bytes'] == 0


def test_delete_foreign_id_changes_nothing(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.post('/api/jobs/delete', json={'ids': [key]}).status_code == 404
    assert folder(key).exists()
    assert owner.get(f'/api/jobs/{key}').status_code == 200


def test_delete_queued_job_is_404(client, make_job):
    key = make_job()
    response = client.post('/api/jobs/delete', json={'ids': [str(key)]})
    assert response.status_code == 404
    assert response.json()['detail'] == 'Arquivo não encontrado'
    assert client.get(f'/api/jobs/{key}').status_code == 200


def test_delete_empty_selection_is_400(client):
    response = client.post('/api/jobs/delete', json={'ids': []})
    assert response.status_code == 400
    assert response.json()['detail'] == 'Selecione pelo menos um vídeo.'


def test_archive_one_id_returns_the_original_file(client, make_job, folder):
    key = make_job()
    finish(key, folder, content=b'abcdefghij')
    response = client.post('/api/jobs/archive', json={'ids': [str(key)]})
    assert response.status_code == 200
    assert response.content == b'abcdefghij'
    assert 'video.mp4' in response.headers['content-disposition']


def test_archive_two_ids_returns_zip_with_video_and_subtitles(client, make_job, folder):
    first = make_job()
    second = make_job(video='bbbbbbbbbbb')
    finish(first, folder, name='um.mp4', content=b'1111')
    finish(second, folder, name='dois.mp4', content=b'2222')
    (folder(first) / 'subtitle.pt-BR.vtt').write_text('WEBVTT\n')
    jobs_repo.finish(first, 'um.mp4', 4, True, ['pt-BR'], 'Concluído')
    response = client.post('/api/jobs/archive', json={'ids': [str(first), str(second)]})
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/zip'
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    assert 'um.mp4' in names
    assert 'dois.mp4' in names
    assert 'um.pt-BR.vtt' in names


def test_archive_foreign_id_is_404(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert stranger.post('/api/jobs/archive', json={'ids': [key]}).status_code == 404


def test_archive_empty_selection_is_400(client):
    response = client.post('/api/jobs/archive', json={'ids': []})
    assert response.status_code == 400
    assert response.json()['detail'] == 'Selecione pelo menos um vídeo.'

