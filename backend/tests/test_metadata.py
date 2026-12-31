def test_preview(client, ytdlp):
    data = client.post('/api/preview', json={'url': 'https://youtu.be/abcdefghijk'}).json()
    assert data['title'] == 'Vídeo de teste'
    assert data['upload_date'] == '2026-01-10'
    assert data['max_height'] == 180
    # Machine translations into uncommon languages (zu) are left out.
    assert data['subtitles'] == [{'code': 'en', 'automatic': False}, {'code': 'pt', 'automatic': False},
                                 {'code': 'pt-orig', 'automatic': True}]


def test_preview_is_cached_and_reused_by_the_job(client, ytdlp):
    body = {'url': 'https://youtu.be/abcdefghijk'}
    client.post('/api/preview', json=body)
    client.post('/api/preview', json=body)
    assert len(ytdlp['calls'].read_text().splitlines()) == 1
    client.post('/api/jobs', json={**body, 'authorized': True})
    assert client.get('/api/jobs').json()[0]['title'] == 'Vídeo de teste'


def test_manual_regional_caption_hides_automatic_family():
    from app.services.metadata import subtitle_options
    info = {
        'subtitles': {'pt-BR': [{}], 'en-US': [{}]},
        'automatic_captions': {'pt': [{}], 'pt-PT': [{}], 'en': [{}], 'ja-orig': [{}], 'es': [{}]},
    }
    assert subtitle_options(info) == [
        {'code': 'en-US', 'automatic': False},
        {'code': 'pt-BR', 'automatic': False},
        {'code': 'es', 'automatic': True},
        {'code': 'ja-orig', 'automatic': True},
    ]


def test_preview_reports_the_reason(client, ytdlp):
    ytdlp['script'].write_text('#!/bin/sh\necho "WARNING: x" >&2\necho "ERROR: Video unavailable" >&2\nexit 1\n')
    response = client.post('/api/preview', json={'url': 'https://youtu.be/abcdefghijk'})
    assert (response.status_code, response.json()['detail']) == (502, 'Video unavailable')
