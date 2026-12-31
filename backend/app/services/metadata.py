"""Read video details with yt-dlp, without downloading the media."""
import json
import re
import subprocess
import threading
import time
from datetime import datetime

BASE = ['yt-dlp', '--ignore-config', '--no-playlist', '--no-colors', '--js-runtimes', 'deno',
        '--socket-timeout', '30', '--retries', '3']
# Automatic captions exist in 100+ machine-translated languages: offer the
# original one and a few common ones.
AUTO_LANGUAGES = ('pt', 'pt-BR', 'pt-PT', 'en', 'es', 'fr')
CACHE_SECONDS = 600
TIMEOUT = 60

_cache = {}
_slots = threading.BoundedSemaphore(2)


class Busy(RuntimeError):
    pass


def clean_error(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith('ERROR:')]
    message = (errors or lines or ['yt-dlp falhou'])[-1]
    return re.sub(r'^ERROR:\s*', '', message)[:1000]


def _codec(value):
    return value if value and value != 'none' else None


def summarize(info):
    try:
        upload_date = datetime.strptime(info.get('upload_date') or '', '%Y%m%d').date()
    except ValueError:
        upload_date = None
    duration = info.get('duration')
    return {
        'title': info.get('title'),
        'channel': info.get('channel') or info.get('uploader'),
        'description': (info.get('description') or '')[:5000] or None,
        'duration': round(duration) if duration else None,
        'view_count': info.get('view_count'),
        'upload_date': upload_date,
        'width': info.get('width'),
        'height': info.get('height'),
        'fps': info.get('fps'),
        'vcodec': _codec(info.get('vcodec')),
        'acodec': _codec(info.get('acodec')),
    }


def subtitle_options(info):
    manual = [c for c in (info.get('subtitles') or {}) if c != 'live_chat']
    manual_families = {c.split('-', 1)[0] for c in manual}
    automatic = [c for c in (info.get('automatic_captions') or {})
                 if c not in manual and (c.endswith('-orig') or c in AUTO_LANGUAGES)
                 and not (c in AUTO_LANGUAGES and c.split('-', 1)[0] in manual_families)]
    return ([{'code': c, 'automatic': False} for c in sorted(manual)]
            + [{'code': c, 'automatic': True} for c in sorted(automatic)])


def cached(url):
    entry = _cache.get(url)
    return entry[1] if entry and time.monotonic() - entry[0] < CACHE_SECONDS else None


def preview(url):
    found = cached(url)
    if found:
        return found
    if not _slots.acquire(timeout=20):
        raise Busy('Muitas consultas ao mesmo tempo. Tente de novo em instantes.')
    try:
        run = subprocess.run([*BASE, '--write-subs', '--write-auto-subs', '-J', '--', url],
                             capture_output=True, text=True, errors='replace', timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError('O YouTube demorou demais para responder') from None
    finally:
        _slots.release()
    if run.returncode:
        raise RuntimeError(clean_error(run.stderr))
    info = json.loads(run.stdout)
    heights = [f.get('height') or 0 for f in info.get('formats') or [] if _codec(f.get('vcodec'))]
    result = {**summarize(info), 'video_id': url.split('v=', 1)[1], 'url': url,
              'max_height': max(heights, default=0) or None, 'subtitles': subtitle_options(info)}
    if len(_cache) >= 200:
        _cache.pop(next(iter(_cache)), None)
    _cache[url] = (time.monotonic(), result)
    return result
