import time,logging
from .db import connect
from .repositories.jobs import claim,recover,update
from .services.queue import wait
from .services.downloader import download
logging.basicConfig(level=logging.INFO)
# Single worker enforced by a session advisory lock; recovery only after previous worker exits.
while True:
    try:
        with connect() as lock:
            if not lock.execute('SELECT pg_try_advisory_lock(88203) AS acquired').fetchone()['acquired']:
                time.sleep(5); continue
            lock.commit(); recover()
            while True:
                lock.execute('SELECT 1'); lock.commit()
                job=claim()
                if not job:
                    try: wait()
                    except Exception: time.sleep(5)
                    continue
                try: download(job)
                except Exception as e: update(job['id'],'error',0,str(e))
    except Exception:
        logging.exception('Worker reconnecting'); time.sleep(5)
