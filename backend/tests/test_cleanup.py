from datetime import datetime, timedelta, timezone

from app.db import connect
from app.repositories import jobs
from app.services.cleanup import run


def test_cleanup_expires_old_files(client, make_job, folder):
    key = make_job()
    folder(key).mkdir()
    (folder(key) / 'video.mp4').write_bytes(b'0123456789')
    jobs.finish(key, 'video.mp4', 10, False, [], 'Concluído')
    with connect() as c:
        c.execute("UPDATE downloads SET expires_at=%s WHERE id=%s",
                  (datetime.now(timezone.utc) - timedelta(minutes=1), key))
    run()
    job = jobs.get(key)
    assert job['status'] == 'expired'
    assert job['filename'] is None
    assert not folder(key).exists()
    assert client.get(f'/api/jobs/{key}/file').status_code == 404
    assert client.get('/api/stats').json()['quota']['used_bytes'] == 0
