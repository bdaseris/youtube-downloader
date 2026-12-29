from uuid import uuid4

from ..db import connect
from ..services.events import publish

# `description` can be long, so it is only returned by get().
COLUMNS = """id,url,video_id,format,quality,status,progress,message,filename,attempts,
created_at,updated_at,title,channel,duration,view_count,upload_date,width,height,fps,
vcodec,acodec,filesize,has_thumbnail,subtitles_requested,subtitles,speed,eta,cancel_requested"""

METADATA = ('title', 'channel', 'description', 'duration', 'view_count', 'upload_date',
            'width', 'height', 'fps', 'vcodec', 'acodec')

ORDER = {
    'newest': 'created_at DESC,id DESC',
    'oldest': 'created_at,id',
    'title': 'lower(coalesce(title,filename,url)),id',
    'largest': 'filesize DESC NULLS LAST,id',
    'longest': 'duration DESC NULLS LAST,id',
}


def _change(sql, params):
    """Run a write that returns the job, then announce it once committed."""
    with connect() as c:
        job = c.execute(f'{sql} RETURNING {COLUMNS}', params).fetchone()
    if job:
        publish(job)
    return job


def create(req, metadata=None):
    key = uuid4()
    metadata = metadata or {}
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(88202)')
        active = c.execute("SELECT count(*) AS n FROM downloads WHERE status IN ('queued','running')").fetchone()['n']
        if active >= 100:
            raise ValueError('Fila cheia')
        job = c.execute(
            f"""INSERT INTO downloads(id,url,format,quality,subtitles_requested,
            title,channel,description,duration,view_count,upload_date)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {COLUMNS}""",
            (key, req.url, req.format, req.quality, req.subtitles,
             *(metadata.get(name) for name in METADATA[:6]))).fetchone()
    publish(job)
    return key


def _filters(q=None, status=None, format=None, since=None, until=None, subtitles=None):
    where, params = ['true'], []
    if q and q.strip():
        for word in q.split():
            escaped = word.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            where.append("concat_ws(' ',title,channel,filename,url) ILIKE %s")
            params.append(f'%{escaped}%')
    if status:
        where.append('status=ANY(%s)')
        params.append(list(status))
    if format:
        where.append('format=ANY(%s)')
        params.append(list(format))
    if since:
        where.append('created_at>=%s')
        params.append(since)
    if until:
        where.append('created_at<%s')
        params.append(until)
    if subtitles is not None:
        where.append('(cardinality(subtitles)>0)=%s')
        params.append(subtitles)
    return ' AND '.join(where), params


def list_jobs(limit, offset, sort='newest', **filters):
    """Return one page and the number of jobs that match the filters."""
    where, params = _filters(**filters)
    with connect() as c:
        total = c.execute(f'SELECT count(*) AS n FROM downloads WHERE {where}', params).fetchone()['n']
        items = c.execute(
            f'SELECT {COLUMNS} FROM downloads WHERE {where} ORDER BY {ORDER[sort]} LIMIT %s OFFSET %s',
            (*params, limit, offset)).fetchall()
    return items, total


def stats():
    with connect() as c:
        rows = c.execute('SELECT status,count(*) AS n,coalesce(sum(filesize),0)::bigint AS bytes '
                         'FROM downloads GROUP BY status').fetchall()
    counts = dict.fromkeys(('queued', 'running', 'done', 'error', 'cancelled'), 0)
    counts.update({r['status']: r['n'] for r in rows})
    return {'counts': counts, 'bytes': sum(r['bytes'] for r in rows if r['status'] == 'done')}


def get(key):
    with connect() as c:
        return c.execute(f'SELECT {COLUMNS},description FROM downloads WHERE id=%s', (key,)).fetchone()


def claim():
    return _change("""UPDATE downloads SET status='running',attempts=attempts+1,updated_at=now(),
        message='Iniciando' WHERE id=(SELECT id FROM downloads WHERE status='queued'
        ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)""", ())


def set_metadata(key, metadata):
    names = [n for n in METADATA if metadata.get(n) is not None]
    if names:
        assignments = ','.join(f'{n}=%s' for n in names)
        _change(f'UPDATE downloads SET {assignments},updated_at=now() WHERE id=%s',
                (*(metadata[n] for n in names), key))


def set_progress(key, progress, message, speed=None, eta=None):
    _change("""UPDATE downloads SET progress=%s,message=%s,speed=%s,eta=%s,updated_at=now()
        WHERE id=%s AND status='running'""", (progress, message[:1000], speed, eta, key))


def finish(key, filename, filesize, has_thumbnail, subtitles, message):
    _change("""UPDATE downloads SET status='done',progress=100,message=%s,filename=%s,filesize=%s,
        has_thumbnail=%s,subtitles=%s,speed=NULL,eta=NULL,cancel_requested=false,updated_at=now()
        WHERE id=%s""", (message, filename, filesize, has_thumbnail, subtitles, key))


def _stop(key, status, message):
    _change("""UPDATE downloads SET status=%s,progress=0,message=%s,filename=NULL,speed=NULL,eta=NULL,
        cancel_requested=false,updated_at=now() WHERE id=%s""", (status, message[:1000], key))


def fail(key, message):
    _stop(key, 'error', message)


def mark_cancelled(key):
    _stop(key, 'cancelled', 'Cancelado')


def request_cancel(key):
    """Queued jobs stop at once; for running jobs the worker sees the flag."""
    return _change("""UPDATE downloads SET cancel_requested=(status='running'),
        message=CASE WHEN status='running' THEN 'Cancelando' ELSE 'Cancelado' END,
        status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,updated_at=now()
        WHERE id=%s AND status IN ('queued','running')""", (key,))


def cancel_requested(key):
    with connect() as c:
        row = c.execute('SELECT cancel_requested FROM downloads WHERE id=%s', (key,)).fetchone()
    return bool(row and row['cancel_requested'])


def recover():
    with connect() as c:
        rows = c.execute(f"""UPDATE downloads SET status=CASE WHEN cancel_requested THEN 'cancelled'
            WHEN attempts>=3 THEN 'error' ELSE 'queued' END,progress=0,speed=NULL,eta=NULL,
            message=CASE WHEN cancel_requested THEN 'Cancelado' ELSE 'Recuperado após interrupção' END,
            cancel_requested=false,updated_at=now() WHERE status='running' RETURNING {COLUMNS}""").fetchall()
    for job in rows:
        publish(job)


def retry(key):
    return _change("""UPDATE downloads SET status='queued',progress=0,attempts=0,message='Na fila',
        cancel_requested=false,updated_at=now() WHERE id=%s AND status IN ('error','cancelled')""", (key,))
