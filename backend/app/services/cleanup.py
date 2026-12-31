import shutil

from ..config import DOWNLOADS
from ..repositories import jobs, sessions


def run():
    for row in jobs.due_for_expiry():
        shutil.rmtree(DOWNLOADS / str(row['id']), ignore_errors=True)
        jobs.mark_expired(row['id'])
    live = jobs.live_ids()
    if DOWNLOADS.exists():
        for child in DOWNLOADS.iterdir():
            if child.name not in live:
                shutil.rmtree(child, ignore_errors=True)
    sessions.delete_stale()
