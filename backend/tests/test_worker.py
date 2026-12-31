import json
import subprocess
import sys
import threading
import time

from app.repositories import jobs
from app.services.downloader import Progress
from app.worker import process


def codecs(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'json', path],
                         capture_output=True, check=True).stdout
    return sorted(s['codec_type'] for s in json.loads(out)['streams'])


def test_video_download(make_job, ytdlp, folder):
    key = make_job(subtitles=['pt', 'en'])
    process(jobs.claim())
    job = jobs.get(key)
    assert (job['status'], job['progress']) == ('done', 100)
    assert (job['title'], job['channel'], job['description']) == ('Vídeo de teste', 'Canal Um', 'Sobre o teste')
    assert (job['duration'], job['height'], job['vcodec']) == (2, 180, 'avc1')
    media = folder(key) / job['filename']
    assert codecs(media) == ['audio', 'video']
    assert job['filesize'] == media.stat().st_size
    # The English subtitle answers 404: the video is still delivered.
    assert job['subtitles'] == ['pt']
    assert job['message'] == 'Concluído, sem a legenda en'
    assert job['has_thumbnail']
    assert {p.name for p in folder(key).iterdir()} == {job['filename'], 'thumbnail.jpg', 'subtitle.pt.vtt'}


def test_falls_back_when_requested_subtitle_fails(make_job, ytdlp, folder, media, tmp_path):
    info = {
        **media,
        'subtitles': {
            'pt-BR': [{'url': media['subtitles']['pt'][0]['url'], 'ext': 'vtt'}],
        },
        'automatic_captions': {
            'pt': [{'url': media['automatic_captions']['zu'][0]['url'], 'ext': 'vtt'}],
        },
    }
    fixture = tmp_path / 'fallback-info.json'
    fixture.write_text(json.dumps(info))
    ytdlp['script'].write_text(f"""#!{sys.executable}
import os, sys
if '-J' in sys.argv:
    print(open({str(fixture)!r}).read())
    raise SystemExit(0)
if '--sub-langs' in sys.argv and sys.argv[sys.argv.index('--sub-langs') + 1] == 'pt':
    print('ERROR: Unable to download video subtitles for \\'pt\\': HTTP Error 429: Too Many Requests', file=sys.stderr)
    raise SystemExit(1)
os.execv(sys.executable, [sys.executable, '-m', 'yt_dlp', *sys.argv[1:]])
""")
    key = make_job(subtitles=['pt'])
    process(jobs.claim())
    job = jobs.get(key)
    assert job['status'] == 'done', job['message']
    assert job['subtitles'] == ['pt']
    assert job['message'] == 'Concluído'
    assert (folder(key) / 'subtitle.pt.vtt').is_file()


def test_mp3_download(make_job, ytdlp, folder):
    key = make_job(format='mp3')
    process(jobs.claim())
    job = jobs.get(key)
    assert job['status'] == 'done', job['message']
    assert job['filename'].endswith('.mp3')
    assert codecs(folder(key) / job['filename']) == ['audio']


def test_failure_keeps_the_reason(make_job, ytdlp):
    ytdlp['script'].write_text('#!/bin/sh\necho "ERROR: Private video" >&2\nexit 1\n')
    key = make_job()
    process(jobs.claim())
    assert (jobs.get(key)['status'], jobs.get(key)['message']) == ('error', 'Private video')


def test_cancel_stops_silent_children_and_removes_files(make_job, ytdlp, folder, tmp_path):
    # A child that prints nothing, like ffmpeg while merging.
    pid = tmp_path / 'pid'
    ytdlp['script'].write_text(f'#!/bin/sh\nsleep 60 &\necho $! > {pid}\nwait\n')
    key = make_job()
    job = jobs.claim()
    thread = threading.Thread(target=process, args=(job,))
    started = time.monotonic()
    thread.start()
    while not (pid.exists() and pid.read_text().strip()):
        time.sleep(.05)
    jobs.request_cancel(key)
    thread.join(15)
    assert not thread.is_alive() and time.monotonic() - started < 15
    assert jobs.get(key)['status'] == 'cancelled'
    assert not folder(key).exists()
    state = subprocess.run(['ps', '-o', 'stat=', '-p', pid.read_text().strip()], capture_output=True, text=True).stdout
    assert state.strip() in ('', 'Z', 'Zs')


def test_progress_is_weighted_and_never_goes_back():
    progress = Progress({'requested_formats': [{'format_id': 'v', 'filesize': 900}, {'format_id': 'a', 'filesize': 100}]})
    assert progress.update({'status': 'downloading', 'downloaded_bytes': 450, 'total_bytes': 900}, 'v') == 45
    assert progress.update({'status': 'finished'}, 'v') == 90
    assert progress.update({'status': 'downloading', 'downloaded_bytes': 0, 'total_bytes': 100}, 'a') == 90
    assert progress.update({'status': 'finished'}, 'a') == 99  # 100 only when the file is ready
