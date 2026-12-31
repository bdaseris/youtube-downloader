"""Tests need PostgreSQL and Redis. They erase the `downloads` table, so the
database comes from TEST_DATABASE_URL and never from the app's DATABASE_URL."""
import functools
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest

os.environ['DATABASE_URL'] = os.environ.get('TEST_DATABASE_URL', 'postgresql://vault:vault@127.0.0.1:5432/vault_test')
os.environ['REDIS_URL'] = os.environ.get('TEST_REDIS_URL', 'redis://127.0.0.1:6379/15')
os.environ['DOWNLOADS_DIR'] = tempfile.mkdtemp(prefix='vault-test-')
os.environ['COOKIE_SECURE'] = 'false'
os.environ['TRUST_PROXY'] = 'false'
os.environ['SENDFILE'] = 'false'
os.environ.setdefault('STORAGE_QUOTA_BYTES', '53687091200')
os.environ.setdefault('MIN_FREE_BYTES', '1073741824')
os.environ.setdefault('DEFAULT_RESERVE_BYTES', '1073741824')


from fastapi.testclient import TestClient  # noqa: E402

from app import migrate  # noqa: E402,F401  (importing it runs the migrations)
from app.config import DOWNLOADS  # noqa: E402
from app.db import connect  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Request  # noqa: E402
from app.repositories import jobs  # noqa: E402
from app.services import metadata  # noqa: E402
from app.services.sessions import issue  # noqa: E402

VIDEO_URL = 'https://www.youtube.com/watch?v=abcdefghijk'


@pytest.fixture(autouse=True)
def clean():
    with connect() as c:
        c.execute('TRUNCATE downloads, sessions CASCADE')
    metadata._cache.clear()
    yield
    for child in DOWNLOADS.iterdir():
        shutil.rmtree(child, ignore_errors=True)


@pytest.fixture
def owner():
    token, row = issue()
    return {'token': token, 'session': row}


@pytest.fixture
def client(owner):
    test_client = TestClient(app)
    test_client.cookies.set('vault_session', owner['token'], domain='testserver.local', path='/')
    return test_client


@pytest.fixture
def make_job(owner):
    def make(video='abcdefghijk', metadata=None, **options):
        request = Request(url=f'https://youtu.be/{video}', authorized=True, **options)
        return jobs.create(request, metadata, owner['session']['id'], '127.0.0.1')
    return make


@pytest.fixture(scope='session')
def media(tmp_path_factory):
    """Local server with a short clip, and the JSON yt-dlp would print for it."""
    root = tmp_path_factory.mktemp('media')
    quiet = ['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi']
    subprocess.run([*quiet, '-i', 'testsrc=size=320x180:rate=24:duration=2', '-pix_fmt', 'yuv420p',
                    '-c:v', 'libx264', root / 'video.mp4'], check=True)
    subprocess.run([*quiet, '-i', 'sine=duration=2', '-c:a', 'aac', root / 'audio.m4a'], check=True)
    subprocess.run([*quiet, '-i', 'testsrc=size=320x180', '-frames:v', '1', root / 'thumb.png'], check=True)
    (root / 'pt.vtt').write_text('WEBVTT\n\n00:00.000 --> 00:01.000\nOlá\n')

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Handler, directory=root))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    video = {'format_id': '137', 'url': f'{base}/video.mp4', 'ext': 'mp4', 'vcodec': 'avc1', 'acodec': 'none',
             'width': 320, 'height': 180, 'fps': 24, 'protocol': 'http',
             'filesize': (root / 'video.mp4').stat().st_size}
    audio = {'format_id': '140', 'url': f'{base}/audio.m4a', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a',
             'protocol': 'http', 'filesize': (root / 'audio.m4a').stat().st_size}
    yield {
        'id': 'abcdefghijk', 'title': 'Vídeo de teste', 'channel': 'Canal Um', 'description': 'Sobre o teste',
        'duration': 2, 'view_count': 1234, 'upload_date': '20260110', 'ext': 'mp4', '_type': 'video',
        'webpage_url': VIDEO_URL, 'extractor': 'youtube', 'extractor_key': 'Youtube',
        'width': 320, 'height': 180, 'fps': 24, 'vcodec': 'avc1', 'acodec': 'mp4a',
        'formats': [audio, video], 'requested_formats': [video, audio],
        'thumbnail': f'{base}/thumb.png', 'thumbnails': [{'url': f'{base}/thumb.png', 'id': '0'}],
        'subtitles': {'pt': [{'url': f'{base}/pt.vtt', 'ext': 'vtt'}],
                      'en': [{'url': f'{base}/missing.vtt', 'ext': 'vtt'}]},
        'automatic_captions': {'pt-orig': [{'url': f'{base}/pt.vtt', 'ext': 'vtt'}],
                               'zu': [{'url': f'{base}/pt.vtt', 'ext': 'vtt'}]},
    }
    server.shutdown()


@pytest.fixture
def ytdlp(tmp_path, monkeypatch, media):
    """Replace only the YouTube lookup; downloads run the real yt-dlp."""
    fixture = tmp_path / 'info.json'
    fixture.write_text(json.dumps(media))
    calls = tmp_path / 'calls.txt'
    binary = tmp_path / 'bin'
    binary.mkdir()
    script = binary / 'yt-dlp'
    script.write_text(f"""#!{sys.executable}
import os, sys
open({str(calls)!r}, 'a').write(' '.join(sys.argv[1:]) + '\\n')
if '-J' in sys.argv:
    print(open({str(fixture)!r}).read())
else:
    os.execv(sys.executable, [sys.executable, '-m', 'yt_dlp', *sys.argv[1:]])
""")
    script.chmod(0o755)
    monkeypatch.setenv('PATH', f'{binary}{os.pathsep}{os.environ["PATH"]}')
    return {'script': script, 'calls': calls}


@pytest.fixture
def folder():
    return lambda key: Path(DOWNLOADS) / str(key)
