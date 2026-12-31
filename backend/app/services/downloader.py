import json
import os
import shutil
import signal
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

from ..config import DOWNLOADS
from ..repositories import jobs
from .metadata import BASE, clean_error, summarize

PROGRESS = '@progress '
FILEPATH = '@file '
CANCEL_POLL = 1


class Cancelled(Exception):
    pass


def format_args(job):
    fmt, h = job['format'], job['quality']
    if fmt == 'mp3':
        return ['-f', 'bestaudio/best']
    audio = 'm4a' if fmt == 'mp4' else 'webm'
    return ['-f', f'bv[height<={h}][ext={fmt}]+ba[ext={audio}]/b[height<={h}][ext={fmt}]']


def metadata_command(job):
    # Asking for subtitles here makes yt-dlp include their addresses in the JSON.
    return [*BASE, *format_args(job), '--write-subs', '--write-auto-subs', '-J', '--', job['url']]


def media_command(job, folder, info):
    args = [*BASE, '--load-info-json', str(info), *format_args(job),
            '--newline', '--progress', '--no-simulate', '--no-quiet', '--restrict-filenames',
            '--progress-template',
            'download:' + PROGRESS + '%(progress.{status,downloaded_bytes,total_bytes,total_bytes_estimate,speed,eta})j'
            ' %(info.format_id)s',
            '--print', 'after_move:' + FILEPATH + '%(filepath)s',
            '-o', str(folder / '%(title).120B-%(id)s.%(ext)s')]
    if job['format'] == 'mp3':
        return args + ['-x', '--audio-format', 'mp3', '--audio-quality', '0']
    return args + ['--merge-output-format', job['format']]


def thumbnail_command(folder, info):
    return [*BASE, '--load-info-json', str(info), '--skip-download', '--write-thumbnail',
            '--convert-thumbnails', 'jpg', '-o', str(folder / 'thumbnail.%(ext)s')]


def subtitle_command(folder, info, language):
    return [*BASE, '--load-info-json', str(info), '--skip-download', '--write-subs', '--write-auto-subs',
            '--sub-langs', language, '--sub-format', 'vtt/best', '--convert-subs', 'vtt',
            '-o', str(folder / 'subtitle.%(ext)s')]


def subtitle_path(folder, language):
    return folder / f'subtitle.{language}.vtt'


def run(key, command, on_line=lambda line: None, stdout_to=None):
    """Run yt-dlp, passing on each line; stop the whole process group on cancel."""
    if jobs.cancel_requested(key):
        raise Cancelled
    finished, cancelled = threading.Event(), threading.Event()
    output = open(stdout_to, 'w') if stdout_to else subprocess.PIPE
    try:
        # A session of its own, so that ffmpeg is stopped together with yt-dlp.
        process = subprocess.Popen(command, stdout=output,
                                   stderr=subprocess.PIPE if stdout_to else subprocess.STDOUT,
                                   text=True, errors='replace', start_new_session=True)
    finally:
        if stdout_to:
            output.close()

    def kill():
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def watch():
        while not finished.wait(CANCEL_POLL):
            try:
                if jobs.cancel_requested(key):
                    cancelled.set()
                    kill()
                    return
            except Exception:
                pass  # Database hiccup: check again on the next turn.

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    tail = deque(maxlen=50)
    try:
        for line in process.stderr if stdout_to else process.stdout:
            line = line.strip()
            if not line.startswith((PROGRESS, FILEPATH)):
                tail.append(line)
            on_line(line)
        code = process.wait()
    finally:
        finished.set()
        if process.poll() is None:
            kill()
            process.wait()
        watcher.join()
        (process.stderr if stdout_to else process.stdout).close()
    if cancelled.is_set():
        raise Cancelled
    if code:
        raise RuntimeError(clean_error('\n'.join(tail)))


class Progress:
    """Turn the progress of each stream into one figure that never goes back."""

    def __init__(self, info):
        streams = info.get('requested_formats') or [info]
        sizes = [s.get('filesize') or s.get('filesize_approx') or 0 for s in streams]
        if not all(sizes):
            sizes = [1] * len(streams)
        self.order = [str(s.get('format_id')) for s in streams]
        self.weights = [size / sum(sizes) for size in sizes]
        self.value = 0.0

    def update(self, data, format_id):
        total = data.get('total_bytes') or data.get('total_bytes_estimate')
        if data.get('status') == 'finished':
            fraction = 1.0
        elif total:
            fraction = min(1.0, (data.get('downloaded_bytes') or 0) / total)
        else:
            fraction = 0.0
        index = self.order.index(format_id) if format_id in self.order else 0
        overall = 100 * (sum(self.weights[:index]) + self.weights[index] * fraction)
        self.value = min(99.0, max(self.value, overall))
        return self.value


def download_media(job, folder, info_path, info):
    key, progress = job['id'], Progress(info)
    state = {'tick': 0.0, 'file': None}

    def on_line(line):
        if line.startswith(FILEPATH):
            state['file'] = Path(line.removeprefix(FILEPATH))
        elif line.startswith(PROGRESS):
            payload, _, format_id = line.removeprefix(PROGRESS).rpartition(' ')
            data = json.loads(payload)
            value = progress.update(data, format_id)
            if time.monotonic() - state['tick'] >= 1:
                eta = data.get('eta')
                jobs.set_progress(key, value, 'Baixando', data.get('speed'), None if eta is None else round(eta))
                state['tick'] = time.monotonic()
        elif line.startswith('[Merger]'):
            jobs.set_progress(key, 99, 'Unindo vídeo e áudio')
        elif line.startswith('[ExtractAudio]'):
            jobs.set_progress(key, 99, 'Convertendo para MP3')

    run(key, media_command(job, folder, info_path), on_line)
    if not state['file'] or not state['file'].is_file():
        raise RuntimeError('Arquivo final não encontrado')
    return state['file']


def subtitle_candidates(language, info):
    """Try the requested track, then a nearby official caption of the same language."""
    prefix = language.split('-', 1)[0]
    available = {**(info.get('automatic_captions') or {}), **(info.get('subtitles') or {})}
    ordered = [language, f'{prefix}-BR', f'{prefix}-PT', prefix, f'{prefix}-orig']
    seen = []
    for code in ordered:
        if code in available and code not in seen:
            seen.append(code)
    return seen or [language]


def fetch_subtitle(job, folder, info_path, language, info):
    key = job['id']
    for candidate in subtitle_candidates(language, info):
        for attempt in range(3):
            try:
                run(key, subtitle_command(folder, info_path, candidate))
            except RuntimeError as error:
                if '429' not in str(error) or attempt == 2:
                    break
                time.sleep(1 + attempt)
                continue
            source = subtitle_path(folder, candidate)
            if source.is_file():
                target = subtitle_path(folder, language)
                if source != target:
                    source.replace(target)
                return True
            break
    return False


def download_extras(job, folder, info_path):
    """Thumbnail and subtitles are optional: failing never loses the media."""
    key, found = job['id'], []
    info = json.loads(info_path.read_text())
    try:
        run(key, thumbnail_command(folder, info_path))
    except RuntimeError:
        pass
    for language in job['subtitles_requested']:
        jobs.set_progress(key, 99, f'Baixando legenda {language}')
        if fetch_subtitle(job, folder, info_path, language, info):
            found.append(language)
    return (folder / 'thumbnail.jpg').is_file(), found


def download(job):
    key, folder = job['id'], DOWNLOADS / str(job['id'])
    folder.mkdir(exist_ok=True, parents=True)
    info_path = folder / 'info.json'
    try:
        jobs.set_progress(key, 0, 'Lendo metadados')
        run(key, metadata_command(job), stdout_to=info_path)
        info = json.loads(info_path.read_text())
        jobs.set_metadata(key, summarize(info))
        media = download_media(job, folder, info_path, info)
        has_thumbnail, subtitles = download_extras(job, folder, info_path)
        missing = [code for code in job['subtitles_requested'] if code not in subtitles]
        message = f"Concluído, sem a legenda {', '.join(missing)}" if missing else 'Concluído'
        jobs.finish(key, media.name, media.stat().st_size, has_thumbnail, subtitles, message)
    except Cancelled:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        info_path.unlink(missing_ok=True)
