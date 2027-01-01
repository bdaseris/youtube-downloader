from datetime import datetime, timedelta, timezone

from app.repositories import jobs

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def finish(key, folder, name='video.mp4', content=b'0123456789', subtitles=()):
    folder(key).mkdir()
    (folder(key) / name).write_bytes(content)
    for code in subtitles:
        (folder(key) / f'subtitle.{code}.vtt').write_text('WEBVTT\n')
    jobs.finish(key, name, len(content), False, list(subtitles), 'Concluído')


def test_create_and_read(client):
    key = client.post('/api/jobs', json={**BODY, 'subtitles': ['pt']}).json()['id']
    job = client.get(f'/api/jobs/{key}').json()
    assert job['status'] == 'queued'
    assert job['video_id'] == 'abcdefghijk'
    assert job['subtitles_requested'] == ['pt']


def test_create_rejects_bad_input(client):
    assert client.post('/api/jobs', json={**BODY, 'url': 'https://example.com'}).status_code == 422


def test_search_and_filters(client, make_job, folder):
    rock = make_job(metadata={'title': 'Show de Rock 100%', 'channel': 'Palco'}, format='mp3')
    make_job(video='bbbbbbbbbbb', metadata={'title': 'Aula de física', 'channel': 'Escola'})
    finish(rock, folder, 'a.mp3', subtitles=['pt'])

    def titles(**params):
        response = client.get('/api/jobs', params=params)
        assert response.status_code == 200
        assert response.headers['x-total-count'] == str(len(response.json()))
        return [j['title'] for j in response.json()]

    assert titles(q='rock palco') == ['Show de Rock 100%']
    assert titles(q='0%') == ['Show de Rock 100%']  # % is text, not a wildcard
    assert titles(q='S%w') == []
    assert titles(status='queued') == ['Aula de física']
    assert len(titles(status=['queued', 'done'])) == 2
    assert titles(format='mp3') == ['Show de Rock 100%']
    assert titles(subtitles='true') == ['Show de Rock 100%']
    assert titles(sort='title') == ['Aula de física', 'Show de Rock 100%']
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert titles(since=tomorrow) == []
    assert len(titles(until=tomorrow)) == 2
    assert client.get('/api/jobs', params={'sort': 'id; DROP TABLE downloads'}).status_code == 422


def test_total_ignores_pagination(client, make_job):
    for _ in range(3):
        make_job()
    response = client.get('/api/jobs', params={'limit': 2, 'offset': 2})
    assert len(response.json()) == 1
    assert response.headers['x-total-count'] == '3'


def test_cancel_queued_then_retry(client, make_job):
    key = make_job()
    assert client.post(f'/api/jobs/{key}/cancel').status_code == 202
    assert jobs.get(key)['status'] == 'cancelled'
    assert jobs.claim() is None
    assert client.post(f'/api/jobs/{key}/cancel').status_code == 409
    assert client.post(f'/api/jobs/{key}/retry').status_code == 202
    assert jobs.get(key)['status'] == 'queued'


def test_cancel_running_only_raises_the_flag(client, make_job):
    key = make_job()
    jobs.claim()
    client.post(f'/api/jobs/{key}/cancel')
    assert jobs.get(key)['status'] == 'running'
    assert jobs.cancel_requested(key)


def test_recovery_respects_cancel(make_job):
    cancelled, interrupted = make_job(), make_job()
    jobs.claim(), jobs.claim()
    jobs.request_cancel(cancelled)
    jobs.recover()
    assert jobs.get(cancelled)['status'] == 'cancelled'
    assert jobs.get(interrupted)['status'] == 'queued'


def test_stream_supports_seeking(client, make_job, folder):
    key = make_job()
    assert client.get(f'/api/jobs/{key}/stream').status_code == 404
    finish(key, folder)
    response = client.get(f'/api/jobs/{key}/stream', headers={'Range': 'bytes=2-4'})
    assert (response.status_code, response.content) == (206, b'234')
    assert response.headers['content-disposition'].startswith('inline')
    assert client.get(f'/api/jobs/{key}/file').headers['content-disposition'].startswith('attachment')


def test_files_outside_the_job_folder_are_refused(client, make_job, folder):
    key = make_job()
    finish(key, folder)
    jobs.finish(key, '../../etc/passwd', 1, False, [], 'Concluído')
    assert client.get(f'/api/jobs/{key}/file').status_code == 404


def test_subtitle_download(client, make_job, folder):
    key = make_job()
    finish(key, folder, subtitles=['pt'])
    response = client.get(f'/api/jobs/{key}/subtitles/pt')
    assert response.text == 'WEBVTT\n'
    assert 'video.pt.vtt' in response.headers['content-disposition']
    assert client.get(f'/api/jobs/{key}/subtitles/en').status_code == 404


def test_stats(client, make_job, folder):
    finish(make_job(), folder)
    make_job()
    body = client.get('/api/stats').json()
    assert body['counts'] == {'queued': 1, 'running': 0, 'done': 1, 'error': 0, 'cancelled': 0, 'expired': 0}
    assert body['bytes'] == 10
    assert body['quota']['limit_bytes'] == 53687091200
    assert body['limits'] == {'session_used': 2, 'session_max': 20, 'session_remaining': 18}


def test_sendfile_sets_accel_redirect(client, make_job, folder, monkeypatch):
    monkeypatch.setattr('app.api.jobs.SENDFILE', True)
    key = make_job()
    finish(key, folder)
    response = client.get(f'/api/jobs/{key}/file')
    assert response.status_code == 200
    assert response.headers['x-accel-redirect'] == f'/internal-downloads/{key}/video.mp4'
    assert response.headers['content-disposition'].startswith('attachment')


def test_api_title_is_vyora_ytd():
    from app.main import app
    assert app.title == 'Vyora YTD API'


def test_scalar_docs_are_served_under_api(client):
    docs = client.get('/api/docs')
    assert docs.status_code == 200
    assert 'text/html' in docs.headers['content-type']
    assert 'scalar' in docs.text.lower()
    assert 'swagger-ui' not in docs.text.lower()

    schema = client.get('/api/openapi.json')
    assert schema.status_code == 200
    assert schema.json()['info']['title'] == 'Vyora YTD API'

    old_docs = client.get('/docs', follow_redirects=False)
    assert old_docs.status_code in {307, 308}
    assert old_docs.headers['location'] == '/api/docs'

    old_schema = client.get('/openapi.json', follow_redirects=False)
    assert old_schema.status_code in {307, 308}
    assert old_schema.headers['location'] == '/api/openapi.json'

    assert client.get('/redoc').status_code == 404


def test_openapi_groups_routes_by_resource(client):
    schema = client.get('/api/openapi.json').json()
    expected = {
        ('/api/preview', 'post'): ('Preview', 'Preview video'),
        ('/api/events', 'get'): ('Events', 'Stream live events'),
        ('/api/stats', 'get'): ('Stats', 'Get session stats'),
        ('/api/jobs', 'get'): ('Jobs', 'List jobs'),
        ('/api/jobs', 'post'): ('Jobs', 'Create job'),
        ('/api/jobs/ids', 'get'): ('Jobs', 'List job ids'),
        ('/api/jobs/delete', 'post'): ('Jobs', 'Delete jobs'),
        ('/api/jobs/archive', 'post'): ('Jobs', 'Download jobs archive'),
        ('/api/jobs/{key}', 'get'): ('Jobs', 'Get job'),
        ('/api/jobs/{key}/retry', 'post'): ('Jobs', 'Retry job'),
        ('/api/jobs/{key}/cancel', 'post'): ('Jobs', 'Cancel job'),
        ('/api/jobs/{key}/file', 'get'): ('Jobs', 'Download job file'),
        ('/api/jobs/{key}/stream', 'get'): ('Jobs', 'Stream job file'),
        ('/api/jobs/{key}/thumbnail', 'get'): ('Jobs', 'Get job thumbnail'),
        ('/api/jobs/{key}/subtitles/{language}', 'get'): ('Jobs', 'Get job subtitle'),
        ('/api/health', 'get'): ('Health', 'Check health'),
    }
    for (path, method), (tag, summary) in expected.items():
        operation = schema['paths'][path][method]
        assert operation['tags'] == [tag]
        assert operation['summary'] == summary
    job_ops = [
        (path, method)
        for path, methods in schema['paths'].items()
        if path.startswith('/api/jobs')
        for method in methods
    ]
    assert job_ops
    assert all(schema['paths'][path][method]['tags'] == ['Jobs'] for path, method in job_ops)

