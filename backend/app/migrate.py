from pathlib import Path
from .db import connect
with connect() as conn:
    conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)')
    conn.execute('SELECT pg_advisory_xact_lock(88201)')
    for p in sorted(Path('/srv/migrations').glob('*.sql')):
        if not conn.execute('SELECT 1 FROM schema_migrations WHERE name=%s',(p.name,)).fetchone():
            conn.execute(p.read_text())
            conn.execute('INSERT INTO schema_migrations VALUES (%s)',(p.name,))
