import tempfile
import zipfile
from pathlib import Path

from ..config import DOWNLOADS
from .downloader import subtitle_path


def build_archive(jobs):
    handle = tempfile.NamedTemporaryFile(prefix='library-', suffix='.zip', delete=False)
    handle.close()
    path = Path(handle.name)
    used = set()
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
        for job in jobs:
            folder = DOWNLOADS / str(job['id'])
            filename = job['filename']
            if filename in used:
                filename = f"{job['id']}-{job['filename']}"
            used.add(filename)
            archive.write(folder / job['filename'], filename)
            stem = filename.rsplit('.', 1)[0]
            for code in job['subtitles']:
                subtitle = subtitle_path(folder, code)
                if subtitle.is_file():
                    archive.write(subtitle, f'{stem}.{code}.vtt')
    return path
