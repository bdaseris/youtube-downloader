import logging
import time

from .db import connect
from .repositories import jobs
from .services.cleanup import run as cleanup
from .services.downloader import Cancelled, download
from .services.queue import wait


def process(job):
    try:
        download(job)
    except Cancelled:
        jobs.mark_cancelled(job['id'])
    except Exception as e:
        jobs.fail(job['id'], str(e))


def main():
    logging.basicConfig(level=logging.INFO)
    # Single worker enforced by a session advisory lock; recovery only after previous worker exits.
    while True:
        try:
            with connect() as lock:
                if not lock.execute('SELECT pg_try_advisory_lock(88203) AS acquired').fetchone()['acquired']:
                    time.sleep(5)
                    continue
                lock.commit()
                jobs.recover()
                cleanup()
                cleaned = time.monotonic()
                while True:
                    lock.execute('SELECT 1')
                    lock.commit()
                    if time.monotonic() - cleaned >= 300:
                        cleanup()
                        cleaned = time.monotonic()
                    job = jobs.claim()
                    if job:
                        process(job)
                        continue
                    try:
                        wait()
                    except Exception:
                        time.sleep(5)
        except Exception:
            logging.exception('Worker reconnecting')
            time.sleep(5)


if __name__ == '__main__':
    main()
