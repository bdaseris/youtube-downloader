from uuid import uuid4
from ..db import connect

def create(req):
    key=uuid4()
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(88202)')
        if c.execute("SELECT count(*) AS n FROM downloads WHERE status IN ('queued','running')").fetchone()['n']>=100: raise ValueError('Fila cheia')
        c.execute('INSERT INTO downloads(id,url,format,quality) VALUES (%s,%s,%s,%s)',(key,req.url,req.format,req.quality))
    return key

def list_jobs(limit,offset):
    with connect() as c: return c.execute('SELECT * FROM downloads ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s',(limit,offset)).fetchall()

def get(key):
    with connect() as c: return c.execute('SELECT * FROM downloads WHERE id=%s',(key,)).fetchone()

def claim():
    with connect() as c:
        return c.execute("""UPDATE downloads SET status='running',attempts=attempts+1,updated_at=now(),message='Iniciando' WHERE id=(SELECT id FROM downloads WHERE status='queued' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""").fetchone()

def update(key,status,progress,message,filename=None):
    with connect() as c: c.execute('UPDATE downloads SET status=%s,progress=%s,message=%s,filename=%s,updated_at=now() WHERE id=%s',(status,progress,message[:1000],filename,key))

def recover():
    with connect() as c: c.execute("UPDATE downloads SET status=CASE WHEN attempts>=3 THEN 'error' ELSE 'queued' END,progress=0,message='Recuperado após interrupção',updated_at=now() WHERE status='running'")

def retry(key):
    with connect() as c: return c.execute("UPDATE downloads SET status='queued',progress=0,attempts=0,message='Na fila',updated_at=now() WHERE id=%s AND status='error' RETURNING id",(key,)).fetchone()
