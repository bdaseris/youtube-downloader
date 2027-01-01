from hashlib import sha256
from uuid import uuid4

from ..config import DEFAULT_RESERVE_BYTES, IP_DOWNLOAD_LIMIT, SESSION_DOWNLOAD_LIMIT
from ..db import connect
from ..services.events import publish
from ..services.quota import ensure_space

# `description` can be long, so it is only returned by get().
COLUMNS = """id,url,video_id,format,quality,status,progress,message,filename,attempts,
created_at,updated_at,title,channel,duration,view_count,upload_date,width,height,fps,
vcodec,acodec,filesize,has_thumbnail,subtitles_requested,subtitles,speed,eta,cancel_requested"""
INTERNAL = COLUMNS + ',session_id'

METADATA = ('title', 'channel', 'description', 'duration', 'view_count', 'upload_date',
            'width', 'height', 'fps', 'vcodec', 'acodec')

ORDER = {
    'newest': 'created_at DESC,id DESC',
    'oldest': 'created_at,id',
    'title': 'lower(coalesce(title,filename,url)),id',
    'largest': 'filesize DESC NULLS LAST,id',
    'longest': 'duration DESC NULLS LAST,id',
}


def _lock_key(value):
    return int.from_bytes(sha256(str(value).encode()).digest()[:8], 'big') % (2**63)


def _public(job):
    if not job:
        return job
    payload = dict(job)
    session_id = payload.pop('session_id', None)
    publish({**payload, 'session_id': str(session_id) if session_id else None})
    return payload


def _change(sql, params):
    """Run a write that returns the job, then announce it once committed."""
    with connect() as c:
        job = c.execute(f'{sql} RETURNING {INTERNAL}', params).fetchone()
    return _public(job)


def create(req, metadata=None, session_id=None, client_ip=None):
    key = uuid4()
    metadata = metadata or {}
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(88202)')
        active = c.execute("SELECT count(*) AS n FROM downloads WHERE status IN ('queued','running')").fetchone()['n']
        if active >= 100:
            raise ValueError('Fila cheia')
        c.execute('SELECT pg_advisory_xact_lock(%s)', (_lock_key(session_id),))
        c.execute('SELECT pg_advisory_xact_lock(%s)', (_lock_key(client_ip),))
        session_n = c.execute(
            """SELECT count(*) AS n FROM downloads
               WHERE session_id=%s AND created_at > now() - interval '24 hours'""",
            (session_id,),
        ).fetchone()['n']
        if session_n >= SESSION_DOWNLOAD_LIMIT:
            raise ValueError('Limite de 20 downloads a cada 24 horas atingido')
        ip_n = c.execute(
            """SELECT count(*) AS n FROM downloads
               WHERE client_ip=%s AND created_at > now() - interval '24 hours'""",
            (client_ip,),
        ).fetchone()['n']
        if ip_n >= IP_DOWNLOAD_LIMIT:
            raise ValueError('Limite de downloads deste endereço a cada 24 horas atingido')
        ensure_space(c)
        job = c.execute(
            f"""INSERT INTO downloads(id,url,format,quality,subtitles_requested,
            title,channel,description,duration,view_count,upload_date,session_id,client_ip,reserved_bytes)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {INTERNAL}""",
            (key, req.url, req.format, req.quality, req.subtitles,
             *(metadata.get(name) for name in METADATA[:6]), session_id, client_ip, DEFAULT_RESERVE_BYTES)).fetchone()
    _public(job)
    return key


def _filters(session_id, q=None, status=None, format=None, since=None, until=None, subtitles=None):
    where, params = ['session_id=%s'], [session_id]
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


def list_jobs(limit, offset, session_id, sort='newest', **filters):
    """Return one page and the number of jobs that match the filters."""
    where, params = _filters(session_id, **filters)
    with connect() as c:
        total = c.execute(f'SELECT count(*) AS n FROM downloads WHERE {where}', params).fetchone()['n']
        items = c.execute(
            f'SELECT {COLUMNS} FROM downloads WHERE {where} ORDER BY {ORDER[sort]} LIMIT %s OFFSET %s',
            (*params, limit, offset)).fetchall()
    return items, total


def list_ids(session_id, sort='newest', **filters):
    where, params = _filters(session_id, **filters)
    with connect() as c:
        rows = c.execute(
            f'SELECT id, coalesce(filesize,0) AS filesize FROM downloads WHERE {where} ORDER BY {ORDER[sort]}',
            params,
        ).fetchall()
    return [str(row['id']) for row in rows], sum(row['filesize'] for row in rows)


def delete_done(ids, session_id):
    keys = [str(key) for key in ids]
    with connect() as c:
        rows = c.execute(
            """SELECT id FROM downloads
               WHERE id = ANY(%s) AND session_id=%s AND status='done'
               FOR UPDATE""",
            (keys, session_id),
        ).fetchall()
        if len(rows) != len(set(keys)):
            return None
        c.execute('DELETE FROM downloads WHERE id = ANY(%s) AND session_id=%s', (keys, session_id))
    return len(rows)


def stats(session_id):
    with connect() as c:
        rows = c.execute(
            'SELECT status,count(*) AS n,coalesce(sum(filesize),0)::bigint AS bytes '
            'FROM downloads WHERE session_id=%s GROUP BY status',
            (session_id,),
        ).fetchall()
        used_today = c.execute(
            """SELECT count(*) AS n FROM downloads
               WHERE session_id=%s AND created_at > now() - interval '24 hours'""",
            (session_id,),
        ).fetchone()['n']
    counts = dict.fromkeys(('queued', 'running', 'done', 'error', 'cancelled', 'expired'), 0)
    counts.update({r['status']: r['n'] for r in rows})
    from ..config import SESSION_DOWNLOAD_LIMIT
    from ..services.quota import usage
    return {
        'counts': counts,
        'bytes': sum(r['bytes'] for r in rows if r['status'] == 'done'),
        'quota': usage(),
        'limits': {
            'session_used': used_today,
            'session_max': SESSION_DOWNLOAD_LIMIT,
            'session_remaining': max(0, SESSION_DOWNLOAD_LIMIT - used_today),
        },
    }


def get(key, session_id=None):
    with connect() as c:
        if session_id is None:
            return c.execute(f'SELECT {COLUMNS},description FROM downloads WHERE id=%s', (key,)).fetchone()
        return c.execute(
            f'SELECT {COLUMNS},description FROM downloads WHERE id=%s AND session_id=%s',
            (key, session_id),
        ).fetchone()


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
        has_thumbnail=%s,subtitles=%s,speed=NULL,eta=NULL,cancel_requested=false,reserved_bytes=0,
        expires_at=now() + interval '7 days',updated_at=now()
        WHERE id=%s""", (message, filename, filesize, has_thumbnail, subtitles, key))


def _stop(key, status, message):
    _change("""UPDATE downloads SET status=%s,progress=0,message=%s,filename=NULL,speed=NULL,eta=NULL,
        cancel_requested=false,reserved_bytes=0,updated_at=now() WHERE id=%s""", (status, message[:1000], key))


def fail(key, message):
    _stop(key, 'error', message)


def mark_cancelled(key):
    _stop(key, 'cancelled', 'Cancelado')


def request_cancel(key, session_id=None):
    """Queued jobs stop at once; for running jobs the worker sees the flag."""
    sql = """UPDATE downloads SET cancel_requested=(status='running'),
        message=CASE WHEN status='running' THEN 'Cancelando' ELSE 'Cancelado' END,
        status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END,
        reserved_bytes=CASE WHEN status='queued' THEN 0 ELSE reserved_bytes END,updated_at=now()
        WHERE id=%s AND status IN ('queued','running')"""
    if session_id is None:
        return _change(sql, (key,))
    return _change(sql + ' AND session_id=%s', (key, session_id))


def cancel_requested(key):
    with connect() as c:
        row = c.execute('SELECT cancel_requested FROM downloads WHERE id=%s', (key,)).fetchone()
    return bool(row and row['cancel_requested'])


def recover():
    with connect() as c:
        rows = c.execute(f"""UPDATE downloads SET status=CASE WHEN cancel_requested THEN 'cancelled'
            WHEN attempts>=3 THEN 'error' ELSE 'queued' END,progress=0,speed=NULL,eta=NULL,
            message=CASE WHEN cancel_requested THEN 'Cancelado' ELSE 'Recuperado após interrupção' END,
            cancel_requested=false,
            reserved_bytes=CASE WHEN cancel_requested OR attempts>=3 THEN 0
                ELSE CASE WHEN reserved_bytes>0 THEN reserved_bytes ELSE %s END END,
            updated_at=now() WHERE status='running' RETURNING {INTERNAL}""",
            (DEFAULT_RESERVE_BYTES,)).fetchall()
    for job in rows:
        _public(job)


def due_for_expiry():
    with connect() as c:
        return c.execute(
            """SELECT id FROM downloads WHERE status='done' AND coalesce(expires_at, created_at + interval '7 days') <= now()"""
        ).fetchall()


def mark_expired(key):
    return _change(
        """UPDATE downloads SET status='expired',filename=NULL,filesize=NULL,reserved_bytes=0,
           has_thumbnail=false,subtitles='{}',message='Expirado',speed=NULL,eta=NULL,updated_at=now()
           WHERE id=%s AND status='done'""",
        (key,),
    )


def live_ids():
    with connect() as c:
        rows = c.execute(
            "SELECT id FROM downloads WHERE status IN ('queued','running','done')"
        ).fetchall()
    return {str(row['id']) for row in rows}


def retry(key, session_id=None):
    """Requeue an error/cancelled job and restore its disk reservation."""
    where = "id=%s AND status IN ('error','cancelled')"
    params = [key]
    if session_id is not None:
        where += ' AND session_id=%s'
        params.append(session_id)
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(88202)')
        row = c.execute(f'SELECT id FROM downloads WHERE {where} FOR UPDATE', params).fetchone()
        if not row:
            return None
        ensure_space(c)
        job = c.execute(
            f"""UPDATE downloads SET status='queued',progress=0,attempts=0,message='Na fila',
            cancel_requested=false,reserved_bytes=%s,updated_at=now()
            WHERE {where} RETURNING {INTERNAL}""",
            (DEFAULT_RESERVE_BYTES, *params),
        ).fetchone()
    return _public(job)
