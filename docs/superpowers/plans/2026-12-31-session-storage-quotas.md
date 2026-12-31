# Sessão anônima, cotas e expiração — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tornar o youtube-downloader utilizável em público no VPS, com sessão anônima por cookie, arquivos privados, 20 downloads/sessão/24 h, 40 downloads/IP/24 h, cota geral de disco e expiração em 7 dias.

**Architecture:** Os vídeos continuam em `downloads/<job-id>/`. O Postgres guarda sessões, jobs, IP, reserva de cota e `expires_at`. Um middleware cria ou renova o cookie `vault_session`. A API só lista e entrega jobs da sessão atual. O worker baixa, marca expiração e limpa pastas a cada 5 minutos. Com `SENDFILE=true`, o Nginx entrega o arquivo depois que a API autoriza.

**Tech Stack:** FastAPI, PostgreSQL 16, Redis 7, yt-dlp, React + Vite, Nginx, Docker Compose, pytest, Vitest.

## Global Constraints

- Vídeos, miniaturas e legendas ficam no volume persistente `downloads/<job-id>/`.
- PostgreSQL guarda sessão, jobs, cotas, IP e datas. O banco não guarda bytes de mídia.
- MinIO / AiStor fica fora desta etapa.
- Biblioteca, histórico, player, download, miniatura, legenda, cancelar e repetir são privados por sessão.
- O UUID do job sozinho não autoriza acesso ao arquivo.
- Cookie `vault_session`, sem login.
- 20 downloads por sessão em janela móvel de 24 horas.
- 40 downloads por IP em janela móvel de 24 horas.
- Cota geral padrão: 50 GiB (`STORAGE_QUOTA_BYTES=53687091200`).
- Retenção: 7 dias após a conclusão do download.
- Entrega de arquivo: a API autoriza; o Nginx entrega o vídeo com Range.
- Cookie: `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age=604800`; `Secure` só com `COOKIE_SECURE=true`.
- Postgres armazena apenas `sha256(token)` em `sessions.token_hash`.
- HTTP 429 sessão: `Limite de 20 downloads a cada 24 horas atingido`
- HTTP 429 IP: `Limite de downloads deste endereço a cada 24 horas atingido`
- HTTP 507: `Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.`
- Job de outra sessão ou inexistente: HTTP 404.
- Respostas JSON de job omitem `session_id`, `client_ip` e dados de `sessions`.
- Testes e Compose local: `COOKIE_SECURE=false`, `TRUST_PROXY=false`, `SENDFILE=false`.
- Produção no VPS: `COOKIE_SECURE=true`, `TRUST_PROXY=true`, `SENDFILE=true`.
- Só criar commit quando o usuário pedir. Os passos de commit abaixo ficam prontos para essa hora.
- Spec: `docs/superpowers/specs/2026-12-31-session-storage-quotas-design.md`.

## File map

| File | Responsibility |
|---|---|
| `backend/migrations/003_sessions_quotas.sql` | Tabela `sessions` e colunas novas em `downloads` |
| `backend/app/config.py` | Cookie, proxy, sendfile, cotas |
| `backend/app/repositories/sessions.py` | SQL de sessões |
| `backend/app/services/sessions.py` | Token, hash, cookie, IP do cliente |
| `backend/app/main.py` | Middleware de sessão |
| `backend/app/repositories/jobs.py` | Jobs por sessão, limites, reserva, expiração |
| `backend/app/services/quota.py` | Espaço usado, livre e bloqueio |
| `backend/app/services/cleanup.py` | Expirar jobs, órfãos, sessões velhas |
| `backend/app/api/jobs.py` | 404 privado, 429, 507, X-Accel-Redirect |
| `backend/app/services/events.py` | SSE filtrado por sessão |
| `backend/app/worker.py` | Limpeza periódica |
| `frontend/nginx.conf` | Proxy, `X-Forwarded-For`, arquivos internos |
| `frontend/src/api.ts` | `credentials: 'include'` e tipos de stats |
| `frontend/src/App.tsx`, `NewDownload.tsx`, `History.tsx` | Cota, restantes, status `expired` |
| `backend/tests/conftest.py` | Cookie e `session_id` nos jobs de teste |
| `README.md`, `.env.example`, `compose.yaml` | Operação pública |

Comandos de teste (na raiz do repo, com Postgres e Redis de teste no ar):

```bash
cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest
cd frontend && npm test
```

---

### Task 1: Configuração

**Files:**
- Modify: `backend/app/config.py`
- Modify: `.env.example`
- Modify: `compose.yaml`
- Modify: `backend/tests/conftest.py`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Consumes: variáveis de ambiente já lidas em `config.py`
- Produces: `COOKIE_SECURE: bool`, `TRUST_PROXY: bool`, `SENDFILE: bool`, `STORAGE_QUOTA_BYTES: int`, `MIN_FREE_BYTES: int`, `DEFAULT_RESERVE_BYTES: int`, `SESSION_COOKIE = 'vault_session'`, `SESSION_MAX_AGE = 604800`, `SESSION_TTL_DAYS = 7`, `SESSION_DOWNLOAD_LIMIT = 20`, `IP_DOWNLOAD_LIMIT = 40`, `FILE_TTL_DAYS = 7`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_config.py`:

```python
from app import config


def test_local_defaults():
    assert config.SESSION_COOKIE == 'vault_session'
    assert config.SESSION_MAX_AGE == 604800
    assert config.SESSION_DOWNLOAD_LIMIT == 20
    assert config.IP_DOWNLOAD_LIMIT == 40
    assert config.FILE_TTL_DAYS == 7
    assert config.STORAGE_QUOTA_BYTES == 53687091200
    assert config.MIN_FREE_BYTES == 1073741824
    assert config.DEFAULT_RESERVE_BYTES == 1073741824
    assert config.COOKIE_SECURE is False
    assert config.TRUST_PROXY is False
    assert config.SENDFILE is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_config.py -v`

Expected: FAIL with `AttributeError` on `SESSION_COOKIE`.

- [ ] **Step 3: Write minimal implementation**

Replace `backend/app/config.py` with:

```python
import os
from pathlib import Path


def _flag(name, default='false'):
    return os.getenv(name, default).lower() in ('1', 'true', 'yes')


DATABASE_URL = os.environ['DATABASE_URL']
REDIS_URL = os.getenv('REDIS_URL', 'redis://redis:6379/0')
DOWNLOADS = Path(os.getenv('DOWNLOADS_DIR', '/downloads'))
MIGRATIONS = Path(__file__).resolve().parent.parent / 'migrations'
QUEUE = 'vault:wakeup'
EVENTS = 'vault:events'
SESSION_COOKIE = 'vault_session'
SESSION_MAX_AGE = 604800
SESSION_TTL_DAYS = 7
SESSION_DOWNLOAD_LIMIT = 20
IP_DOWNLOAD_LIMIT = 40
FILE_TTL_DAYS = 7
COOKIE_SECURE = _flag('COOKIE_SECURE', 'false')
TRUST_PROXY = _flag('TRUST_PROXY', 'false')
SENDFILE = _flag('SENDFILE', 'false')
STORAGE_QUOTA_BYTES = int(os.getenv('STORAGE_QUOTA_BYTES', '53687091200'))
MIN_FREE_BYTES = int(os.getenv('MIN_FREE_BYTES', '1073741824'))
DEFAULT_RESERVE_BYTES = int(os.getenv('DEFAULT_RESERVE_BYTES', '1073741824'))
```

Replace `.env.example` with:

```text
POSTGRES_PASSWORD=replace_with_random_alphanumeric_password
COOKIE_SECURE=false
TRUST_PROXY=false
SENDFILE=false
STORAGE_QUOTA_BYTES=53687091200
MIN_FREE_BYTES=1073741824
DEFAULT_RESERVE_BYTES=1073741824
```

In `compose.yaml`, add the same keys under `x-backend.environment` (keep `DATABASE_URL` and `REDIS_URL`):

```yaml
    COOKIE_SECURE: ${COOKIE_SECURE:-false}
    TRUST_PROXY: ${TRUST_PROXY:-false}
    SENDFILE: ${SENDFILE:-false}
    STORAGE_QUOTA_BYTES: ${STORAGE_QUOTA_BYTES:-53687091200}
    MIN_FREE_BYTES: ${MIN_FREE_BYTES:-1073741824}
    DEFAULT_RESERVE_BYTES: ${DEFAULT_RESERVE_BYTES:-1073741824}
```

At the top of `backend/tests/conftest.py`, after the existing `os.environ` lines, add:

```python
os.environ['COOKIE_SECURE'] = 'false'
os.environ['TRUST_PROXY'] = 'false'
os.environ['SENDFILE'] = 'false'
os.environ.setdefault('STORAGE_QUOTA_BYTES', '53687091200')
os.environ.setdefault('MIN_FREE_BYTES', '1073741824')
os.environ.setdefault('DEFAULT_RESERVE_BYTES', '1073741824')
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_config.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/config.py backend/tests/test_config.py backend/tests/conftest.py .env.example compose.yaml
git commit -m "$(cat <<'EOF'
feat(backend): adiciona configuração de sessão, cota e entrega de arquivos

EOF
)"
```

---

### Task 2: Migration 003

**Files:**
- Create: `backend/migrations/003_sessions_quotas.sql`
- Modify: `backend/tests/conftest.py`
- Test: `backend/tests/test_schema.py`

**Interfaces:**
- Consumes: `app.migrate` já aplica `migrations/*.sql` em ordem
- Produces: tabela `sessions`; colunas `downloads.session_id`, `client_ip`, `expires_at`, `reserved_bytes`; status `expired`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_schema.py`:

```python
from app.db import connect


def test_sessions_table_and_download_columns():
    with connect() as c:
        sessions = c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='sessions'"
        ).fetchall()
        downloads = c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name='downloads'"
        ).fetchall()
        status = c.execute(
            "SELECT pg_get_constraintdef(oid) AS def FROM pg_constraint WHERE conname='downloads_status_check'"
        ).fetchone()
    assert {row['column_name'] for row in sessions} >= {'id', 'token_hash', 'created_at', 'last_seen_at'}
    assert {row['column_name'] for row in downloads} >= {'session_id', 'client_ip', 'expires_at', 'reserved_bytes'}
    assert 'expired' in status['def']
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_schema.py -v`

Expected: FAIL because `sessions` does not exist.

- [ ] **Step 3: Write minimal implementation**

Create `backend/migrations/003_sessions_quotas.sql`:

```sql
CREATE TABLE IF NOT EXISTS sessions (
  id uuid PRIMARY KEY,
  token_hash bytea NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE downloads DROP CONSTRAINT IF EXISTS downloads_status_check;
ALTER TABLE downloads ADD CONSTRAINT downloads_status_check
  CHECK (status IN ('queued','running','done','error','cancelled','expired'));

ALTER TABLE downloads
  ADD COLUMN IF NOT EXISTS session_id uuid REFERENCES sessions(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS client_ip inet,
  ADD COLUMN IF NOT EXISTS expires_at timestamptz,
  ADD COLUMN IF NOT EXISTS reserved_bytes bigint NOT NULL DEFAULT 0;

UPDATE downloads
SET expires_at = created_at + interval '7 days'
WHERE status = 'done' AND expires_at IS NULL;

CREATE INDEX IF NOT EXISTS downloads_session_created_idx ON downloads (session_id, created_at DESC);
CREATE INDEX IF NOT EXISTS downloads_client_ip_created_idx ON downloads (client_ip, created_at DESC);
CREATE INDEX IF NOT EXISTS downloads_expires_done_idx ON downloads (expires_at) WHERE status = 'done';
```

In `backend/tests/conftest.py`, change `clean()` to:

```python
@pytest.fixture(autouse=True)
def clean():
    with connect() as c:
        c.execute('TRUNCATE downloads, sessions CASCADE')
    metadata._cache.clear()
    yield
    for child in DOWNLOADS.iterdir():
        shutil.rmtree(child, ignore_errors=True)
```

`import app.migrate` in conftest already runs migrations on import. If the test database already applied 001 and 002, the next pytest run applies 003.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_schema.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/migrations/003_sessions_quotas.sql backend/tests/test_schema.py backend/tests/conftest.py
git commit -m "$(cat <<'EOF'
feat(backend): migration de sessões, cota e expiração

EOF
)"
```

---

### Task 3: Repositório e serviço de sessão

**Files:**
- Create: `backend/app/repositories/sessions.py`
- Create: `backend/app/services/sessions.py`
- Modify: `backend/app/repositories/__init__.py`
- Test: `backend/tests/test_sessions.py`

**Interfaces:**
- Consumes: `SESSION_COOKIE`, `SESSION_MAX_AGE`, `SESSION_TTL_DAYS`, `COOKIE_SECURE`, `TRUST_PROXY`
- Produces:
  - `sessions.create(token_hash: bytes) -> dict` with `id`
  - `sessions.get_by_hash(token_hash: bytes) -> dict | None`
  - `sessions.touch(session_id) -> None`
  - `sessions.delete_stale() -> int`
  - `hash_token(token: str) -> bytes`
  - `new_token() -> str`
  - `issue() -> tuple[str, dict]` returns `(token, session)`
  - `resolve(token: str | None) -> tuple[str, dict, bool]` returns `(token, session, created)`
  - `client_ip(request) -> str`
  - `set_cookie(response, token) -> None`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_sessions.py`:

```python
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.services.sessions import hash_token, issue, resolve


def test_issue_stores_only_the_hash():
    token, session = issue()
    with connect() as c:
        row = c.execute('SELECT token_hash FROM sessions WHERE id=%s', (session['id'],)).fetchone()
    assert row['token_hash'] == hash_token(token)
    assert token.encode() not in row['token_hash']


def test_resolve_reuses_valid_token():
    token, session = issue()
    again, resolved, created = resolve(token)
    assert created is False
    assert again == token
    assert resolved['id'] == session['id']


def test_resolve_replaces_stale_session():
    token, session = issue()
    with connect() as c:
        c.execute(
            "UPDATE sessions SET last_seen_at=%s WHERE id=%s",
            (datetime.now(timezone.utc) - timedelta(days=8), session['id']),
        )
    new_token, resolved, created = resolve(token)
    assert created is True
    assert new_token != token
    assert resolved['id'] != session['id']
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_sessions.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.services.sessions`.

- [ ] **Step 3: Write minimal implementation**

Create `backend/app/repositories/sessions.py`:

```python
from uuid import uuid4

from ..db import connect


def create(token_hash):
    key = uuid4()
    with connect() as c:
        return c.execute(
            'INSERT INTO sessions(id, token_hash) VALUES (%s,%s) RETURNING id, created_at, last_seen_at',
            (key, token_hash),
        ).fetchone()


def get_by_hash(token_hash):
    with connect() as c:
        return c.execute(
            """SELECT id, created_at, last_seen_at FROM sessions
               WHERE token_hash=%s AND last_seen_at > now() - interval '7 days'""",
            (token_hash,),
        ).fetchone()


def touch(session_id):
    with connect() as c:
        c.execute('UPDATE sessions SET last_seen_at=now() WHERE id=%s', (session_id,))


def delete_stale():
    with connect() as c:
        rows = c.execute(
            "DELETE FROM sessions WHERE last_seen_at <= now() - interval '7 days' RETURNING id"
        ).fetchall()
    return len(rows)
```

Create `backend/app/services/sessions.py`:

```python
import hashlib
import ipaddress
import secrets

from fastapi import Request, Response

from ..config import COOKIE_SECURE, SESSION_COOKIE, SESSION_MAX_AGE, TRUST_PROXY
from ..repositories import sessions


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def issue():
    token = new_token()
    return token, sessions.create(hash_token(token))


def resolve(token: str | None):
    if token:
        session = sessions.get_by_hash(hash_token(token))
        if session:
            sessions.touch(session['id'])
            return token, session, False
    token, session = issue()
    return token, session, True


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get('x-forwarded-for', '')
        first = forwarded.split(',')[0].strip()
        if first:
            ipaddress.ip_address(first)
            return first
    host = request.client.host if request.client else '127.0.0.1'
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        # Starlette TestClient uses the host name "testclient", which is not an inet.
        return '127.0.0.1'


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_MAX_AGE, httponly=True,
        secure=COOKIE_SECURE, samesite='lax', path='/',
    )
```

Write `backend/app/repositories/__init__.py`:

```python
from . import jobs, sessions
```

If `ipaddress.ip_address` raises on a malformed forwarded header, catch `ValueError` in `client_ip` and fall back to `request.client.host`. Add that fallback in the same function:

```python
        if first:
            try:
                ipaddress.ip_address(first)
                return first
            except ValueError:
                pass
```

`downloads.client_ip` is `inet`. The TestClient host `testclient` is stored as `127.0.0.1`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_sessions.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/repositories/sessions.py backend/app/repositories/__init__.py backend/app/services/sessions.py backend/tests/test_sessions.py
git commit -m "$(cat <<'EOF'
feat(backend): cria sessão anônima com hash do token

EOF
)"
```

---

### Task 4: Middleware de cookie

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_session_middleware.py`

**Interfaces:**
- Consumes: `resolve()`, `set_cookie()`, `SESSION_COOKIE`
- Produces: `request.state.session` em `/api/*` exceto `/api/health`; `Set-Cookie` quando a sessão é nova ou renovada

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_session_middleware.py`:

```python
def test_health_does_not_set_session_cookie(client):
    response = client.get('/api/health')
    assert response.status_code == 200
    assert 'vault_session' not in response.cookies


def test_first_api_call_sets_cookie_and_second_reuses_it(client):
    first = client.get('/api/stats')
    assert first.status_code == 200
    token = first.cookies['vault_session']
    second = client.get('/api/stats')
    assert second.cookies.get('vault_session', token) == token
    assert client.cookies['vault_session'] == token
```

Keep the existing `client` fixture as `TestClient(app)` for this task. Task 5 will pin a known session on `client`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_session_middleware.py -v`

Expected: FAIL because `/api/stats` does not set `vault_session`.

- [ ] **Step 3: Write minimal implementation**

Replace `backend/app/main.py` with:

```python
from fastapi import FastAPI, Request
from .api.jobs import router
from .config import SESSION_COOKIE
from .db import connect
from .services.sessions import resolve, set_cookie

app = FastAPI(title='youtube-downloader API')
app.include_router(router)


@app.middleware('http')
async def session_middleware(request: Request, call_next):
    path = request.url.path
    if not path.startswith('/api/') or path == '/api/health':
        return await call_next(request)
    token, session, _created = resolve(request.cookies.get(SESSION_COOKIE))
    request.state.session = session
    response = await call_next(request)
    set_cookie(response, token)
    return response


@app.get('/api/health')
def health():
    with connect() as c:
        c.execute('SELECT 1')
    return {'status': 'ok'}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_session_middleware.py tests/test_api.py -v`

Expected: middleware tests PASS. Existing API tests may still PASS because jobs are not yet filtered by session.

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/main.py backend/tests/test_session_middleware.py
git commit -m "$(cat <<'EOF'
feat(backend): middleware de cookie vault_session

EOF
)"
```

---

### Task 5: Jobs privados por sessão

**Files:**
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/app/models.py`
- Modify: `backend/tests/conftest.py`
- Modify: `backend/tests/test_api.py`
- Test: `backend/tests/test_privacy.py`

**Interfaces:**
- Consumes: `request.state.session['id']`, `client_ip(request)`
- Produces:
  - `jobs.create(req, metadata=None, session_id=None, client_ip=None)`
  - `jobs.get(key, session_id=None)` — `session_id=None` só para worker/testes internos
  - `jobs.list_jobs(..., session_id)`
  - `jobs.retry(key, session_id=None)` — a API sempre passa `session_id`; `None` fica só para chamadas internas
  - `jobs.request_cancel(key, session_id=None)` — mesma regra
  - `jobs.stats(session_id)`
  - `Status` inclui `'expired'`
  - API devolve 404 quando o job não pertence à sessão

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_privacy.py`:

```python
from fastapi.testclient import TestClient

from app.main import app

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def test_lists_are_private_to_the_session():
    owner, stranger = TestClient(app), TestClient(app)
    key = owner.post('/api/jobs', json=BODY).json()['id']
    assert owner.get('/api/jobs').json()[0]['id'] == key
    assert stranger.get('/api/jobs').json() == []
    assert stranger.get(f'/api/jobs/{key}').status_code == 404
    assert stranger.post(f'/api/jobs/{key}/cancel').status_code == 404
    assert 'session_id' not in owner.get(f'/api/jobs/{key}').json()
    assert 'client_ip' not in owner.get(f'/api/jobs/{key}').json()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_privacy.py -v`

Expected: FAIL because the stranger still sees the job.

- [ ] **Step 3: Write minimal implementation**

In `backend/app/models.py` change:

```python
Status = Literal['queued', 'running', 'done', 'error', 'cancelled', 'expired']
```

In `backend/app/repositories/jobs.py`:

1. Keep public `COLUMNS` without `session_id` and `client_ip`.
2. Add `INTERNAL = COLUMNS + ',session_id'`.
3. Change `create` to accept `session_id` and `client_ip`, insert those columns, keep the queue lock `88202`.
4. Change `list_jobs` to require `session_id` and add `session_id=%s` to `_filters`.
5. Change `get(key, session_id=None)` so a provided `session_id` adds `AND session_id=%s`.
6. Change `retry(key, session_id=None)` and `request_cancel(key, session_id=None)` so a provided `session_id` is added to the `WHERE`. The API always passes the current session. Internal tests may omit it.
7. Change `stats(session_id)` to filter `WHERE session_id=%s`.
8. `_change` keeps publishing the public row; Task 11 will add `session_id` to the event payload.

`create` signature and insert:

```python
def create(req, metadata=None, session_id=None, client_ip=None):
    key = uuid4()
    metadata = metadata or {}
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(88202)')
        active = c.execute("SELECT count(*) AS n FROM downloads WHERE status IN ('queued','running')").fetchone()['n']
        if active >= 100:
            raise ValueError('Fila cheia')
        job = c.execute(
            f"""INSERT INTO downloads(id,url,format,quality,subtitles_requested,
            title,channel,description,duration,view_count,upload_date,session_id,client_ip)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {COLUMNS}""",
            (key, req.url, req.format, req.quality, req.subtitles,
             *(metadata.get(name) for name in METADATA[:6]), session_id, client_ip)).fetchone()
    publish(job)
    return key
```

`get`:

```python
def get(key, session_id=None):
    with connect() as c:
        if session_id is None:
            return c.execute(f'SELECT {COLUMNS},description FROM downloads WHERE id=%s', (key,)).fetchone()
        return c.execute(
            f'SELECT {COLUMNS},description FROM downloads WHERE id=%s AND session_id=%s',
            (key, session_id),
        ).fetchone()
```

`list_jobs` / `_filters`: add parameter `session_id` and `where.append('session_id=%s')`.

`stats`:

```python
def stats(session_id):
    with connect() as c:
        rows = c.execute(
            'SELECT status,count(*) AS n,coalesce(sum(filesize),0)::bigint AS bytes '
            'FROM downloads WHERE session_id=%s GROUP BY status',
            (session_id,),
        ).fetchall()
    counts = dict.fromkeys(('queued', 'running', 'done', 'error', 'cancelled', 'expired'), 0)
    counts.update({r['status']: r['n'] for r in rows})
    return {'counts': counts, 'bytes': sum(r['bytes'] for r in rows if r['status'] == 'done')}
```

In `backend/app/api/jobs.py`, read the session from `request: Request` on every job route. Example for listing and create:

```python
from fastapi import APIRouter, HTTPException, Query, Request, Response
from ..services.sessions import client_ip

def listing(request: Request, response: Response, ...):
    items, total = jobs.list_jobs(..., session_id=request.state.session['id'])
    ...

@router.post('/jobs', status_code=202)
def create(req: RequestModel, request: Request):
    try:
        key = jobs.create(req, metadata.cached(req.url), request.state.session['id'], client_ip(request))
    except ValueError as e:
        raise HTTPException(429, str(e))
    notify()
    return {'id': key}
```

Rename the Pydantic body if needed: the current `create(req: Request)` conflicts with FastAPI `Request`. Use:

```python
from ..models import Request as DownloadRequest
def create(req: DownloadRequest, request: Request):
```

Apply the same `request.state.session['id']` to `detail`, `retry`, `cancel`, `stats`, and `done_job`. `done_job` must call `jobs.get(key, request.state.session['id'])`.

In `backend/tests/conftest.py`, bind `make_job` to a session so worker tests still insert valid rows. Add:

```python
from app.services.sessions import issue

@pytest.fixture
def session():
    _token, row = issue()
    return row

@pytest.fixture
def make_job(session):
    def make(video='abcdefghijk', metadata=None, **options):
        request = Request(url=f'https://youtu.be/{video}', authorized=True, **options)
        return jobs.create(request, metadata, session['id'], '127.0.0.1')
    return make
```

API tests that use `client` + `make_job` will break because `client` gets a different session from the middleware. Fix those tests to create jobs through `client.post('/api/jobs', json=BODY)` or give `client` the same session cookie.

Preferred fixture update:

```python
@pytest.fixture
def client(session):
    token, row = issue()
    # replace the unused session fixture usage:
```

Do this instead, replacing the `session` fixture above:

```python
@pytest.fixture
def owner():
    token, row = issue()
    return {'token': token, 'session': row}

@pytest.fixture
def client(owner):
    test_client = TestClient(app)
    test_client.cookies.set('vault_session', owner['token'])
    return test_client

@pytest.fixture
def make_job(owner):
    def make(video='abcdefghijk', metadata=None, **options):
        request = Request(url=f'https://youtu.be/{video}', authorized=True, **options)
        return jobs.create(request, metadata, owner['session']['id'], '127.0.0.1')
    return make
```

Update `test_stats` expected `counts` to include `'expired': 0`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_privacy.py tests/test_api.py tests/test_worker.py tests/test_events.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/repositories/jobs.py backend/app/api/jobs.py backend/app/models.py backend/tests/conftest.py backend/tests/test_api.py backend/tests/test_privacy.py
git commit -m "$(cat <<'EOF'
feat(backend): restringe jobs e arquivos à sessão do cookie

EOF
)"
```

---

### Task 6: Arquivos privados e expirados

**Files:**
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/tests/test_api.py`
- Test: `backend/tests/test_privacy.py`

**Interfaces:**
- Consumes: `done_job` já filtrado por sessão (Task 5)
- Produces: file/stream/thumbnail/subtitles de outra sessão ou `expired` retornam 404

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_privacy.py`:

```python
from app.repositories import jobs as jobs_repo


def finish(key, folder, name='video.mp4', content=b'0123456789', subtitles=()):
    folder(key).mkdir()
    (folder(key) / name).write_bytes(content)
    (folder(key) / 'thumbnail.jpg').write_bytes(b'jpg')
    for code in subtitles:
        (folder(key) / f'subtitle.{code}.vtt').write_text('WEBVTT\n')
    jobs_repo.finish(key, name, len(content), True, list(subtitles), 'Concluído')


def test_stranger_cannot_read_files(folder):
    owner, stranger = TestClient(app), TestClient(app)
    owner.get('/api/stats')
    stranger.get('/api/stats')
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder, subtitles=['pt'])
    for path in (f'/api/jobs/{key}/file', f'/api/jobs/{key}/stream',
                 f'/api/jobs/{key}/thumbnail', f'/api/jobs/{key}/subtitles/pt'):
        assert owner.get(path).status_code == 200
        assert stranger.get(path).status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_privacy.py::test_stranger_cannot_read_files -v`

Expected: FAIL if Task 5 left `done_job` without session filter; PASS for 404 if Task 5 already wired `done_job`. If it already passes, keep the test as the lock for this behavior.

- [ ] **Step 3: Write minimal implementation**

Confirm `done_job` in `backend/app/api/jobs.py` is:

```python
def done_job(key, request: Request):
    job = jobs.get(key, request.state.session['id'])
    if not job or job['status'] != 'done' or not job['filename']:
        raise HTTPException(404, 'Arquivo não encontrado')
    return job
```

Update `file`, `stream`, `thumbnail`, and `subtitle` to receive `request: Request` and call `done_job(key, request)`. Status `expired` fails the `status != 'done'` check and returns 404.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_privacy.py tests/test_api.py -v`

Expected: PASS, including `test_stream_supports_seeking`.

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/api/jobs.py backend/tests/test_privacy.py
git commit -m "$(cat <<'EOF'
feat(backend): bloqueia download de arquivo de outra sessão

EOF
)"
```

---

### Task 7: Limite de 20 por sessão e 40 por IP

**Files:**
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_limits.py`

**Interfaces:**
- Consumes: `SESSION_DOWNLOAD_LIMIT`, `IP_DOWNLOAD_LIMIT`, `session_id`, `client_ip`
- Produces: `jobs.create` raises `ValueError` with the exact 429 messages from the spec; retry does not insert a new row

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_limits.py`:

```python
from fastapi.testclient import TestClient

from app.main import app
from app.repositories import jobs

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def test_session_limit_is_20_and_retry_does_not_count():
    client = TestClient(app)
    ids = [client.post('/api/jobs', json=BODY).json()['id'] for _ in range(20)]
    blocked = client.post('/api/jobs', json=BODY)
    assert blocked.status_code == 429
    assert blocked.json()['detail'] == 'Limite de 20 downloads a cada 24 horas atingido'
    jobs.fail(ids[0], 'falhou')
    assert client.post(f'/api/jobs/{ids[0]}/retry').status_code == 202
    assert client.post('/api/jobs', json=BODY).status_code == 429


def test_ip_limit_is_40_across_sessions():
    clients = [TestClient(app) for _ in range(41)]
    for client in clients[:40]:
        assert client.post('/api/jobs', json=BODY).status_code == 202
    blocked = clients[40].post('/api/jobs', json=BODY)
    assert blocked.status_code == 429
    assert blocked.json()['detail'] == 'Limite de downloads deste endereço a cada 24 horas atingido'
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_limits.py -v`

Expected: FAIL because the 21st create still returns 202. The queue limit of 100 still allows 21 queued jobs.

- [ ] **Step 3: Write minimal implementation**

In `jobs.create`, after the queue lock and before insert, add:

```python
from hashlib import sha256
from ..config import DEFAULT_RESERVE_BYTES, IP_DOWNLOAD_LIMIT, SESSION_DOWNLOAD_LIMIT

def _lock_key(value):
    return int.from_bytes(sha256(str(value).encode()).digest()[:8], 'big') % (2**63)

# inside the same connection, after the queue check:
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
```

Keep `HTTPException(429, str(e))` in the API. `retry` stays an `UPDATE` and does not call `create`.

The IP test uses `TestClient`, whose `request.client.host` is `testclient`. All 41 clients share that host, so the IP counter works with `TRUST_PROXY=false`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_limits.py tests/test_api.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/repositories/jobs.py backend/tests/test_limits.py
git commit -m "$(cat <<'EOF'
feat(backend): limita 20 downloads por sessão e 40 por IP

EOF
)"
```

---

### Task 8: Cota geral de armazenamento

**Files:**
- Create: `backend/app/services/quota.py`
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Test: `backend/tests/test_quota.py`

**Interfaces:**
- Consumes: `STORAGE_QUOTA_BYTES`, `MIN_FREE_BYTES`, `DEFAULT_RESERVE_BYTES`, `DOWNLOADS`
- Produces:
  - `quota.usage() -> dict` with `used_bytes`, `limit_bytes`, `available_bytes`, `blocked`
  - `quota.ensure_space(connection)` raises `OSError` with the 507 message
  - `jobs.create` sets `reserved_bytes=DEFAULT_RESERVE_BYTES`
  - `jobs.finish` sets `reserved_bytes=0` and `expires_at=now()+7 days`
  - `jobs.fail`, `jobs.mark_cancelled`, queued cancel set `reserved_bytes=0`

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_quota.py`:

```python
from fastapi.testclient import TestClient

from app.main import app

BODY = {'url': 'https://youtu.be/abcdefghijk', 'authorized': True}


def test_create_returns_507_when_quota_is_full(monkeypatch):
    monkeypatch.setattr('app.services.quota.STORAGE_QUOTA_BYTES', 10)
    monkeypatch.setattr('app.config.STORAGE_QUOTA_BYTES', 10)
    client = TestClient(app)
    response = client.post('/api/jobs', json=BODY)
    assert response.status_code == 507
    assert response.json()['detail'] == 'Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.'
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_quota.py -v`

Expected: FAIL because create still returns 202.

- [ ] **Step 3: Write minimal implementation**

Create `backend/app/services/quota.py`:

```python
import shutil

from ..config import DEFAULT_RESERVE_BYTES, DOWNLOADS, MIN_FREE_BYTES, STORAGE_QUOTA_BYTES
from ..db import connect

FULL = 'Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.'


def used_bytes(connection=None):
    sql = """SELECT
        coalesce(sum(filesize) FILTER (WHERE status='done'),0)::bigint
        + coalesce(sum(reserved_bytes) FILTER (WHERE status IN ('queued','running')),0)::bigint
        AS n FROM downloads"""
    if connection is None:
        with connect() as c:
            return c.execute(sql).fetchone()['n']
    return connection.execute(sql).fetchone()['n']


def usage():
    used = used_bytes()
    available = max(0, STORAGE_QUOTA_BYTES - used)
    free = shutil.disk_usage(DOWNLOADS).free
    blocked = used + DEFAULT_RESERVE_BYTES > STORAGE_QUOTA_BYTES or free < MIN_FREE_BYTES + DEFAULT_RESERVE_BYTES
    return {
        'limit_bytes': STORAGE_QUOTA_BYTES,
        'used_bytes': used,
        'available_bytes': available,
        'blocked': blocked,
    }


def ensure_space(connection):
    used = used_bytes(connection)
    free = shutil.disk_usage(DOWNLOADS).free
    if used + DEFAULT_RESERVE_BYTES > STORAGE_QUOTA_BYTES or free < MIN_FREE_BYTES + DEFAULT_RESERVE_BYTES:
        raise OSError(FULL)
```

In `jobs.create`, after the IP check and before insert:

```python
from ..services.quota import ensure_space
ensure_space(c)
```

Insert `reserved_bytes` with `DEFAULT_RESERVE_BYTES`.

In `finish`:

```python
def finish(key, filename, filesize, has_thumbnail, subtitles, message):
    _change("""UPDATE downloads SET status='done',progress=100,message=%s,filename=%s,filesize=%s,
        has_thumbnail=%s,subtitles=%s,speed=NULL,eta=NULL,cancel_requested=false,reserved_bytes=0,
        expires_at=now() + interval '7 days',updated_at=now()
        WHERE id=%s""", (message, filename, filesize, has_thumbnail, subtitles, key))
```

In `_stop` and in the queued branch of `request_cancel`, set `reserved_bytes=0`.

In `backend/app/api/jobs.py` `create`:

```python
    except ValueError as e:
        raise HTTPException(429, str(e))
    except OSError as e:
        raise HTTPException(507, str(e))
```

The quota test monkeypatches `STORAGE_QUOTA_BYTES` to 10, which is smaller than `DEFAULT_RESERVE_BYTES` (1 GiB), so `ensure_space` raises.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_quota.py tests/test_worker.py tests/test_limits.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/services/quota.py backend/app/repositories/jobs.py backend/app/api/jobs.py backend/tests/test_quota.py
git commit -m "$(cat <<'EOF'
feat(backend): bloqueia downloads quando a cota de disco acaba

EOF
)"
```

---

### Task 9: Stats com cota e limite da sessão

**Files:**
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/tests/test_api.py`
- Test: `backend/tests/test_privacy.py`

**Interfaces:**
- Consumes: `jobs.stats(session_id)`, `quota.usage()`, `SESSION_DOWNLOAD_LIMIT`
- Produces: JSON de `/api/stats` no formato da spec

- [ ] **Step 1: Write the failing test**

Replace `test_stats` in `backend/tests/test_api.py` with:

```python
def test_stats(client, make_job, folder):
    finish(make_job(), folder)
    make_job()
    body = client.get('/api/stats').json()
    assert body['counts'] == {'queued': 1, 'running': 0, 'done': 1, 'error': 0, 'cancelled': 0, 'expired': 0}
    assert body['bytes'] == 10
    assert body['quota']['limit_bytes'] == 53687091200
    assert body['limits'] == {'session_used': 2, 'session_max': 20, 'session_remaining': 18}
```

Append to `backend/tests/test_privacy.py`:

```python
def test_stats_bytes_are_private(folder):
    owner, stranger = TestClient(app), TestClient(app)
    key = owner.post('/api/jobs', json=BODY).json()['id']
    finish(key, folder)
    assert owner.get('/api/stats').json()['bytes'] == 10
    assert stranger.get('/api/stats').json()['bytes'] == 0
    assert stranger.get('/api/stats').json()['quota']['used_bytes'] >= 10
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_api.py::test_stats tests/test_privacy.py::test_stats_bytes_are_private -v`

Expected: FAIL because `/api/stats` ainda não devolve `quota` nem `limits`.

- [ ] **Step 3: Write minimal implementation**

```python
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
```

```python
@router.get('/stats')
def stats(request: Request):
    return jobs.stats(request.state.session['id'])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_api.py::test_stats tests/test_privacy.py::test_stats_bytes_are_private -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/repositories/jobs.py backend/app/api/jobs.py backend/tests/test_api.py backend/tests/test_privacy.py
git commit -m "$(cat <<'EOF'
feat(backend): stats por sessão com cota global e limite diário

EOF
)"
```

---

### Task 10: Limpeza de 7 dias

**Files:**
- Create: `backend/app/services/cleanup.py`
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/worker.py`
- Test: `backend/tests/test_cleanup.py`

**Interfaces:**
- Consumes: `DOWNLOADS`, `jobs.finish`, `sessions.delete_stale`
- Produces: `cleanup.run() -> None`; jobs `done` vencidos viram `expired` e perdem a pasta

- [ ] **Step 1: Write the failing test**

Create `backend/tests/test_cleanup.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_cleanup.py -v`

Expected: FAIL with `ModuleNotFoundError` for `app.services.cleanup`.

- [ ] **Step 3: Write minimal implementation**

Add to `backend/app/repositories/jobs.py`:

```python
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
```

Create `backend/app/services/cleanup.py`:

```python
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
```

In `backend/app/worker.py`, import `time` already exists. After `jobs.recover()` and inside the idle loop, run cleanup every 300 seconds:

```python
from .services.cleanup import run as cleanup

# after recover():
                cleanup()
                cleaned = time.monotonic()
                while True:
                    lock.execute('SELECT 1')
                    lock.commit()
                    if time.monotonic() - cleaned >= 300:
                        cleanup()
                        cleaned = time.monotonic()
                    job = jobs.claim()
                    ...
```

Keep the existing wait/claim structure; only insert the cleanup calls.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_cleanup.py tests/test_worker.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/services/cleanup.py backend/app/repositories/jobs.py backend/app/worker.py backend/tests/test_cleanup.py
git commit -m "$(cat <<'EOF'
feat(backend): expira arquivos com 7 dias e libera a cota

EOF
)"
```

---

### Task 11: SSE filtrado por sessão

**Files:**
- Modify: `backend/app/repositories/jobs.py`
- Modify: `backend/app/services/events.py`
- Modify: `backend/app/api/jobs.py`
- Modify: `backend/tests/test_events.py`
- Test: `backend/tests/test_events.py`

**Interfaces:**
- Consumes: `request.state.session['id']`
- Produces: `events.stream(session_id)`; payload ao browser sem `session_id`; jobs de outra sessão não saem no stream

- [ ] **Step 1: Write the failing test**

Replace `test_changes_reach_the_stream` in `backend/tests/test_events.py` with:

```python
def test_changes_reach_the_stream(make_job, owner):
    async def scenario():
        stream = events.stream(owner['session']['id'])
        assert 'connected' in await anext(stream)
        key = await asyncio.to_thread(make_job)
        created = await asyncio.wait_for(anext(stream), 5)
        await asyncio.to_thread(jobs.request_cancel, key, owner['session']['id'])
        cancelled = await asyncio.wait_for(anext(stream), 5)
        await stream.aclose()
        return key, created, cancelled

    key, created, cancelled = asyncio.run(scenario())
    payloads = [json.loads(e.split('data: ', 1)[1]) for e in (created, cancelled)]
    assert [p['id'] for p in payloads] == [str(key)] * 2
    assert 'session_id' not in payloads[0]
```

Add:

```python
def test_stream_hides_other_sessions(make_job, owner):
    from app.services.sessions import issue
    _token, other = issue()

    async def scenario():
        stream = events.stream(other['id'])
        assert 'connected' in await anext(stream)
        await asyncio.to_thread(make_job)
        try:
            event = await asyncio.wait_for(anext(stream), 1)
        except TimeoutError:
            event = None
        await stream.aclose()
        return event

    event = asyncio.run(scenario())
    assert event is None or event.startswith(':')
```

`jobs.request_cancel(key, session_id=None)` already accepts an optional session after Task 5. This test passes the owner session. Worker recovery still uses SQL, not this helper.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_events.py -v`

Expected: FAIL because `stream()` takes no `session_id`.

- [ ] **Step 3: Write minimal implementation**

In `jobs._change` and `create`, publish a dict that includes `session_id`. Read it with `RETURNING {COLUMNS},session_id`, then:

```python
def _public(job):
    if not job:
        return job
    payload = dict(job)
    session_id = payload.pop('session_id', None)
    publish({**payload, 'session_id': str(session_id) if session_id else None})
    return payload
```

Use `_public` wherever a job is returned to the API or published. `get()` for the API must not include `session_id` in the JSON.

Replace `events.stream`:

```python
async def stream(session_id):
    client = aioredis.Redis.from_url(REDIS_URL, socket_connect_timeout=2)
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    wanted = str(session_id)
    try:
        await pubsub.subscribe(EVENTS)
        yield 'retry: 3000\n\n: connected\n\n'
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            message = await pubsub.get_message(timeout=1)
            if message:
                payload = json.loads(message['data'])
                if payload.get('session_id') != wanted:
                    continue
                payload.pop('session_id', None)
                yield f"event: job\ndata: {json.dumps(payload)}\n\n"
                last = loop.time()
            elif loop.time() - last >= HEARTBEAT:
                yield ': ping\n\n'
                last = loop.time()
    except redis.RedisError:
        return
    finally:
        await pubsub.aclose()
        await client.aclose()
```

```python
@router.get('/events')
async def live_events(request: Request):
    return StreamingResponse(events.stream(request.state.session['id']), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_events.py tests/test_api.py -v`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/repositories/jobs.py backend/app/services/events.py backend/app/api/jobs.py backend/tests/test_events.py
git commit -m "$(cat <<'EOF'
feat(backend): filtra eventos ao vivo pela sessão

EOF
)"
```

---

### Task 12: Nginx e X-Accel-Redirect

**Files:**
- Modify: `backend/app/api/jobs.py`
- Modify: `frontend/nginx.conf`
- Modify: `compose.yaml`
- Modify: `frontend/Dockerfile` (volume is compose, not Dockerfile)
- Test: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: `SENDFILE`, `done_job`, `inside`
- Produces: with `SENDFILE=true`, response has `X-Accel-Redirect: /internal-downloads/<id>/<name>`; with `SENDFILE=false`, current `FileResponse` and Range 206 remain

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/test_api.py`:

```python
def test_sendfile_sets_accel_redirect(client, make_job, folder, monkeypatch):
    monkeypatch.setattr('app.api.jobs.SENDFILE', True)
    key = make_job()
    finish(key, folder)
    response = client.get(f'/api/jobs/{key}/file')
    assert response.status_code == 200
    assert response.headers['x-accel-redirect'] == f'/internal-downloads/{key}/video.mp4'
    assert response.headers['content-disposition'].startswith('attachment')
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_api.py::test_sendfile_sets_accel_redirect tests/test_api.py::test_stream_supports_seeking -v`

Expected: FAIL on missing `x-accel-redirect`. Seeking test still PASS.

- [ ] **Step 3: Write minimal implementation**

In `backend/app/api/jobs.py` import `SENDFILE` and add:

```python
from fastapi.responses import FileResponse, Response, StreamingResponse
from ..config import DOWNLOADS, SENDFILE

def send_file(path, filename, inline=False, media_type=None, cache=None):
    disposition = 'inline' if inline else 'attachment'
    headers = {'Content-Disposition': f'{disposition}; filename="{filename}"'}
    if media_type:
        headers['Content-Type'] = media_type
    if cache:
        headers['Cache-Control'] = cache
    if SENDFILE:
        headers['X-Accel-Redirect'] = f'/internal-downloads/{path.parent.name}/{path.name}'
        return Response(status_code=200, headers=headers, media_type=media_type)
    return FileResponse(path, filename=filename, content_disposition_type=disposition,
                        media_type=media_type, headers=headers)
```

Use `send_file` in `file`, `stream`, `thumbnail`, and `subtitle`. Stream uses `inline=True`. Thumbnail uses `cache='private, max-age=86400'`. Subtitle uses `media_type='text/vtt'`.

`Content-Disposition` with quotes is enough here because `restrict-filenames` already limits names. Keep the existing `inside()` check before `send_file`.

Replace `frontend/nginx.conf` with:

```nginx
server {
 listen 80;
 root /usr/share/nginx/html;
 location / { try_files $uri /index.html; }
 location /api/events {
  proxy_pass http://api:8000;
  proxy_http_version 1.1;
  proxy_set_header Connection "";
  proxy_set_header Host $host;
  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  proxy_set_header X-Forwarded-Proto $scheme;
  proxy_buffering off;
  proxy_read_timeout 1h;
 }
 location /api/ {
  proxy_pass http://api:8000;
  proxy_set_header Host $host;
  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  proxy_set_header X-Forwarded-Proto $scheme;
  proxy_read_timeout 300s;
 }
 location /internal-downloads/ {
  internal;
  alias /downloads/;
 }
 location /docs { proxy_pass http://api:8000; }
 location /openapi.json { proxy_pass http://api:8000; }
}
```

In `compose.yaml`, give `web` the downloads mount:

```yaml
  web:
    build: ./frontend
    ports: ["127.0.0.1:8080:80"]
    depends_on: [api]
    volumes:
      - ./downloads:/downloads:ro
    restart: unless-stopped
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest tests/test_api.py -v`

Expected: PASS. `test_stream_supports_seeking` still sees 206 because tests keep `SENDFILE=false`.

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add backend/app/api/jobs.py backend/tests/test_api.py frontend/nginx.conf compose.yaml
git commit -m "$(cat <<'EOF'
feat: Nginx entrega arquivos depois da autorização da API

EOF
)"
```

---

### Task 13: Interface de sessão, cota e expiração

**Files:**
- Modify: `frontend/src/api.ts`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/src/components/NewDownload.tsx`
- Modify: `frontend/src/components/History.tsx`
- Modify: `frontend/src/test/app.test.tsx`
- Test: `frontend/src/test/app.test.tsx`

**Interfaces:**
- Consumes: `/api/stats` com `quota` e `limits`
- Produces: `fetch` com `credentials: 'include'`; UI mostra restantes e bloqueia novo download quando `quota.blocked`

- [ ] **Step 1: Write the failing test**

In `frontend/src/test/app.test.tsx`, record `credentials` in the fetch stub:

```tsx
requests.push({ method, url, body: options.body && JSON.parse(String(options.body)), credentials: options.credentials });
```

Update the stats stub:

```tsx
    if (url.pathname === '/api/stats')
      return json({
        counts: { queued: 0, running: 0, done: 1, error: 0, cancelled: 0, expired: 0 },
        bytes: 4_600_000,
        quota: { limit_bytes: 53687091200, used_bytes: 4600000, available_bytes: 53682591200, blocked: false },
        limits: { session_used: 1, session_max: 20, session_remaining: 19 },
      });
```

Add tests:

```tsx
test('sends cookies with API calls', async () => {
  open();
  await screen.findByText(/guardados/);
  expect(requests[0].credentials).toBe('include');
});

test('shows remaining downloads and blocks when storage is full', async () => {
  vi.stubGlobal('fetch', async (path: string, options: RequestInit = {}) => {
    const url = new URL(path, 'http://localhost');
    const json = (body: unknown, headers = {}) => new Response(JSON.stringify(body), { headers });
    if (url.pathname === '/api/stats')
      return json({
        counts: { queued: 0, running: 0, done: 0, error: 0, cancelled: 0, expired: 0 },
        bytes: 0,
        quota: { limit_bytes: 100, used_bytes: 100, available_bytes: 0, blocked: true },
        limits: { session_used: 3, session_max: 20, session_remaining: 17 },
      });
    if (url.pathname === '/api/jobs') return json([], { 'X-Total-Count': '0' });
    return json({});
  });
  open();
  expect(await screen.findByText('17 downloads restantes nas próximas 24 horas')).toBeTruthy();
  expect(screen.getByText('Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Adicionar à fila' })).toHaveProperty('disabled', true);
});
```

Keep the library test: `video` `src` stays `/api/jobs/1/stream`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test`

Expected: FAIL because `credentials` is undefined and the remaining/blocked texts are missing.

- [ ] **Step 3: Write minimal implementation**

In `frontend/src/api.ts`:

```ts
export type Status = 'queued' | 'running' | 'done' | 'error' | 'cancelled' | 'expired';
export type Stats = {
  counts: Record<Status, number>;
  bytes: number;
  quota: { limit_bytes: number; used_bytes: number; available_bytes: number; blocked: boolean };
  limits: { session_used: number; session_max: number; session_remaining: number };
};

async function send(path: string, options?: RequestInit): Promise<Response> {
  const response = await fetch(path, { credentials: 'include', ...options });
  ...
}
```

In `frontend/src/App.tsx` header system area:

```tsx
        {data && <span>{bytes(data.bytes)} guardados</span>}
        {data && <span>{data.limits.session_remaining} downloads restantes nas próximas 24 horas</span>}
```

Pass `stats` into `Downloads` or call `useStats()` inside `NewDownload`. In `NewDownload.tsx`:

```tsx
import { useStats } from '../hooks';
const { data: stats } = useStats();
const blocked = Boolean(stats?.quota.blocked);
...
        {blocked && (
          <p className="bad" role="alert">
            Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.
          </p>
        )}
        <button className="primary" disabled={add.isPending || blocked}>Adicionar à fila</button>
```

In `History.tsx` add `expired: 'Expirado'` to `STATUS`. The save link stays only for `done`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test`

Expected: PASS

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add frontend/src/api.ts frontend/src/App.tsx frontend/src/components/NewDownload.tsx frontend/src/components/History.tsx frontend/src/test/app.test.tsx
git commit -m "$(cat <<'EOF'
feat(frontend): mostra cota, limite diário e envia cookie de sessão

EOF
)"
```

---

### Task 14: README e verificação completa

**Files:**
- Modify: `README.md`
- Test: full backend and frontend suites

**Interfaces:**
- Consumes: all previous tasks
- Produces: README alinhado à spec; suíte verde

- [ ] **Step 1: Write the failing check**

The README still says: `Sem autenticação, somente loopback. Não exponha à rede. Sem quotas, limpeza automática ou autenticação.`

That sentence is now false. Treat the README update as the deliverable; there is no unit test for prose.

- [ ] **Step 2: Confirm the old sentence is still present**

Run: `grep -n "Sem quotas" README.md`

Expected: one match.

- [ ] **Step 3: Update README**

Replace the reliability/operation paragraphs that deny auth, quotas, and cleanup with:

```markdown
Postgres é a fonte de verdade da fila, do histórico, das sessões e das cotas. Cada visitante recebe o cookie `vault_session` (HttpOnly, sem login) e só vê os próprios downloads. O UUID do job não abre o arquivo de outra sessão. Limite: 20 downloads por sessão e 40 por IP a cada 24 horas. Os arquivos ficam em downloads/<uuid> por 7 dias; o worker apaga o que venceu e libera a cota `STORAGE_QUOTA_BYTES` (padrão 50 GiB). Sem espaço, novos downloads recebem HTTP 507.

Redis usa lista persistente AOF para notificações de trabalho; se a notificação falhar ou for consumida antes do processamento, o worker consulta Postgres novamente em até aproximadamente 5 segundos quando ocioso. Não há dual-write crítico. Claim transacional com SKIP LOCKED. Um worker por instalação, protegido por advisory lock de sessão; ao reiniciar, trabalhos interrompidos são reenfileirados até 3 tentativas. Não é garantia exactly-once: em falhas pode haver reexecução. Não escale horizontalmente esta versão. Um processo yt-dlp por vez. Histórico paginado e retry manual de erros e cancelados. O progresso soma vídeo e áudio, conforme o tamanho de cada um.

## Operação
`docker compose down` preserva volumes; NÃO use `down -v` se quiser manter histórico. Atualização: `docker compose build --pull --no-cache && docker compose up -d`. Backup: `docker compose exec -T postgres pg_dump -U vault -d vault > vault.sql` e copie downloads separadamente. Para backup consistente, pare o worker primeiro. O frontend tem lockfile; o backend ainda não. Fixe versões e digests para produção. Em produção use HTTPS, `COOKIE_SECURE=true`, `TRUST_PROXY=true` e `SENDFILE=true`. Redis e Postgres não publicam portas. Use somente conteúdos autorizados e respeite os termos da plataforma.
```

Keep the rest of the README (install, features, tests, v2 notes).

- [ ] **Step 4: Run the full suites**

Run:

```bash
cd backend && TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest
cd ../frontend && npm test && npm run build
```

Expected: all tests PASS, frontend build succeeds.

- [ ] **Step 5: Commit** (somente se o usuário pedir)

```bash
git add README.md
git commit -m "$(cat <<'EOF'
docs: descreve sessão anônima, cotas e expiração de 7 dias

EOF
)"
```

---

## Spec coverage

| Spec requirement | Task |
|---|---|
| Disco para mídia, Postgres para metadados | 2, 8, 10 |
| Cookie `vault_session` e hash no banco | 3, 4 |
| Middleware em `/api/*` exceto health; preview exige sessão | 4 |
| Jobs e arquivos privados por sessão | 5, 6 |
| JSON sem `session_id` / `client_ip` | 5, 11 |
| 20/sessão e 40/IP em 24 h; retry não conta | 7 |
| Cota 50 GiB, reserva, HTTP 507 | 8, 9 |
| Stats com quota e limits | 9, 13 |
| Expiração 7 dias e limpeza no worker | 8, 10 |
| SSE filtrado | 11 |
| Nginx Range / X-Accel-Redirect | 12 |
| Frontend credentials, bloqueio, expired | 13 |
| README e env de produção | 1, 14 |
| Fora de escopo: MinIO, login, link público | nenhuma tarefa |
