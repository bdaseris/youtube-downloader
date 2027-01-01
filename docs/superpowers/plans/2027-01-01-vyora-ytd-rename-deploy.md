# Vyora YTD: nome visível, README e deploy no Coolify — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Renomear o produto visível para Vyora YTD, reescrever o README em inglês com quatro diagramas Mermaid e adicionar o Compose de produção para o Coolify.

**Architecture:** O Compose local `compose.yaml` continua para WSL. O Coolify usa `deploy/docker-compose.yml`, com contexto de build na raiz, só o serviço `web` exposto e volume nomeado para `downloads`. O cookie `vault_session`, o banco `vault` e a interface em português permanecem.

**Tech Stack:** React + Vite, FastAPI, Docker Compose, Coolify, Mermaid, Vitest, pytest.

## Global Constraints

- Nome visível: **Vyora YTD**. Título da API: **Vyora YTD API**.
- Onde o nome muda: `frontend/index.html`, cabeçalho, `frontend/package.json`, `frontend/package-lock.json`, `README.md` e `backend/app/main.py`.
- Permanecem iguais: cookie `vault_session`, banco e usuário `vault`, pasta `downloads`, visual atual e o idioma da interface.
- Compose local `compose.yaml` continua para WSL, em `http://localhost:8080`.
- Produção: `deploy/docker-compose.yml`, contexto de build na raiz, `web` com `expose: 80`, sem porta publicada no host.
- Volumes nomeados: Postgres, Redis e downloads.
- Produção: `COOKIE_SECURE=true`, `TRUST_PROXY=true`, `SENDFILE=true`.
- Domínio futuro: `https://ytd.umbrsoft.com`, só no serviço `web`.
- README em inglês, com diagramas de arquitetura, download, sessão/cotas e deploy Coolify.
- Biblioteca entra no texto do README, sem diagrama próprio.
- Branch: `feat/vyora-ytd`. Não alterar `main`.
- Só criar commit, pull request, repositório `brunorafaeI/vyora-ytd` ou aplicação Coolify quando o usuário pedir.
- Não disparar o primeiro deploy no Coolify.
- Spec: `docs/superpowers/specs/2027-01-01-vyora-ytd-rename-deploy-design.md`.
- O host não tem Python nem ffmpeg. Testes de backend rodam em Docker na rede do Compose.

Comando padrão dos testes de backend, a partir da raiz do worktree, com o Compose local no ar:

```bash
set -a && . ./.env && set +a && docker run --rm --network youtube-downloader_default --user root -v "$PWD/backend:/srv" -w /srv -e TEST_DATABASE_URL="postgresql://vault:${POSTGRES_PASSWORD}@postgres:5432/vault_test" -e TEST_REDIS_URL="redis://redis:6379/15" youtube-downloader-api bash -lc 'apt-get update -qq && apt-get install -y -qq procps >/dev/null && pip install -q -r requirements-dev.txt && python -m pytest'
```

Frontend: `cd frontend && npm test && npm run build`.

## File map

| File | Responsibility |
|---|---|
| `frontend/index.html` | Título da aba **Vyora YTD** |
| `frontend/src/App.tsx` | Nome no cabeçalho |
| `frontend/package.json` | Nome do pacote `vyora-ytd` |
| `frontend/package-lock.json` | Mesmo nome do pacote |
| `frontend/src/test/app.test.tsx` | Teste do nome no cabeçalho |
| `backend/app/main.py` | Título `Vyora YTD API` |
| `backend/tests/test_api.py` | Teste do título da API |
| `README.md` | Documento de entrada em inglês com Mermaid |
| `frontend/Dockerfile` | Build a partir da raiz do repositório |
| `backend/Dockerfile` | Build a partir da raiz do repositório |
| `.dockerignore` | Contexto de build da raiz |
| `compose.yaml` | Compose local apontando para os Dockerfiles da raiz |
| `deploy/docker-compose.yml` | Compose de produção para o Coolify |
| `.env.example` | Chaves locais e de produção, sem senha real |
| `docs/superpowers/specs/2027-01-01-vyora-ytd-rename-deploy-design.md` | Spec aprovado |
| `docs/superpowers/plans/2027-01-01-vyora-ytd-rename-deploy.md` | Este plano |

---

### Task 1: Worktree isolado

**Files:**
- Create: `.worktrees/feat-vyora-ytd/` (checkout da branch)

**Interfaces:**
- Consumes: `main` atual, já com o merge da Biblioteca
- Produces: worktree em `.worktrees/feat-vyora-ytd` na branch `feat/vyora-ytd`

- [ ] **Step 1: Confirmar ignore e criar o worktree**

```bash
git check-ignore -q .worktrees
git worktree add .worktrees/feat-vyora-ytd -b feat/vyora-ytd
```

Expected: `git -C .worktrees/feat-vyora-ytd branch --show-current` imprime `feat/vyora-ytd`.

- [ ] **Step 2: Copiar o `.env` e os documentos desta etapa**

```bash
cp .env .worktrees/feat-vyora-ytd/.env
mkdir -p .worktrees/feat-vyora-ytd/docs/superpowers/specs .worktrees/feat-vyora-ytd/docs/superpowers/plans
cp docs/superpowers/specs/2027-01-01-vyora-ytd-rename-deploy-design.md .worktrees/feat-vyora-ytd/docs/superpowers/specs/
cp docs/superpowers/plans/2027-01-01-vyora-ytd-rename-deploy.md .worktrees/feat-vyora-ytd/docs/superpowers/plans/
```

- [ ] **Step 3: Subir o Compose local a partir da `main`, se ainda estiver parado**

Os testes de backend usam a rede `youtube-downloader_default`.

```bash
docker compose up -d
docker compose ps
```

Expected: `postgres` e `redis` healthy. Não reconstruir a `main` com o código da feature ainda.

---

### Task 2: Nome visível Vyora YTD

**Files:**
- Modify: `frontend/index.html`
- Modify: `frontend/src/App.tsx`
- Modify: `frontend/package.json`
- Modify: `frontend/package-lock.json`
- Modify: `frontend/src/test/app.test.tsx`
- Modify: `backend/app/main.py`
- Modify: `backend/tests/test_api.py`

**Interfaces:**
- Consumes: cabeçalho atual em `frontend/src/App.tsx` e `FastAPI(title=...)`
- Produces: texto visível `Vyora YTD` e título `Vyora YTD API`

- [ ] **Step 1: Write the failing frontend test**

No fim de `frontend/src/test/app.test.tsx`:

```tsx
test('shows the Vyora YTD name in the header', async () => {
  open();
  expect(await screen.findByRole('link', { name: 'Vyora YTD' })).toBeTruthy();
});
```

- [ ] **Step 2: Run the frontend test to verify it fails**

```bash
cd frontend && npm test -- src/test/app.test.tsx
```

Expected: FAIL, o link ainda se chama `youtube-downloader`.

- [ ] **Step 3: Write the failing backend test**

No fim de `backend/tests/test_api.py`:

```python
def test_api_title_is_vyora_ytd():
    from app.main import app
    assert app.title == 'Vyora YTD API'
```

- [ ] **Step 4: Run the backend test to verify it fails**

Rodar o comando padrão de backend com `python -m pytest tests/test_api.py::test_api_title_is_vyora_ytd -v`.

Expected: FAIL, o título ainda é `youtube-downloader API`.

- [ ] **Step 5: Apply the visible rename**

`frontend/index.html`:

```html
<title>Vyora YTD</title>
```

`frontend/src/App.tsx`, dentro do link `.brand`:

```tsx
        Vyora YTD
```

`frontend/package.json`:

```json
  "name": "vyora-ytd",
```

`frontend/package-lock.json`, nas duas ocorrências de `"name": "youtube-downloader"`:

```json
  "name": "vyora-ytd",
```

e

```json
      "name": "vyora-ytd",
```

`backend/app/main.py`:

```python
app = FastAPI(title='Vyora YTD API')
```

Não alterar `vault_session`, `vault`, favicon, cores nem o restante da interface em português.

- [ ] **Step 6: Run tests to verify they pass**

```bash
cd frontend && npm test && npm run build
```

Rodar o comando padrão de backend com `python -m pytest tests/test_api.py::test_api_title_is_vyora_ytd -v`.

Expected: frontend PASS; o teste do título PASS.

- [ ] **Step 7: Commit only if the user asked**

Não criar commit neste passo, salvo pedido explícito.

---

### Task 3: README em inglês com Mermaid

**Files:**
- Modify: `README.md`

**Interfaces:**
- Consumes: comportamento atual descrito no README em português e no spec
- Produces: `README.md` em inglês com quatro diagramas Mermaid

- [ ] **Step 1: Replace `README.md` with the English document**

Escrever exatamente este conteúdo:

````markdown
# Vyora YTD

Vyora YTD is a self-hosted YouTube downloader. Paste a link, preview the video, choose format and subtitles, and keep the files in a private session library.

Stack: React, Vite, TypeScript, TanStack Query, FastAPI, a Python worker, PostgreSQL, Redis, and Nginx.

The web UI is in Portuguese. This README is the English operations guide.

## Local install on WSL2

Extract the repository on the Linux filesystem, for example `~/projects/vyora-ytd`.

```bash
cp .env.example .env
# Edit .env: set a random alphanumeric password with no URL reserved characters
mkdir -p downloads
sudo chown 1000:1000 downloads
docker compose up -d --build
```

Open http://localhost:8080. Swagger: http://localhost:8080/docs. Logs: `docker compose logs -f worker api`. The `downloads` folder is persistent. From Windows Explorer, use `\\wsl.localhost`. If the repository lives on `/mnt/c`, adjust permissions as needed.

## Features

- **Preview:** pasting a link shows thumbnail, title, channel, duration, and available subtitles.
- **Subtitles:** up to 5 languages per download, saved as `.vtt`. Automatic captions appear in the original language and in Portuguese, English, Spanish, and French. If a subtitle fails, the video is still delivered.
- **Cancel:** works for queued and running jobs. Partial files are deleted.
- **Search and filters:** title, channel or link, status, format, period, and sort order.
- **Library:** plays video and audio in the browser, with subtitles and metadata. Switch between grid and list, select one or more items, download one file or a ZIP, and remove the selection after confirmation.
- **Live updates:** Server-Sent Events at `/api/events`. If the connection drops, the page polls the API every 2 seconds.

Before a download finishes, thumbnails come from `i.ytimg.com` in the browser. After that, the local copy is used.

## Architecture

```mermaid
flowchart LR
  Browser["Browser"] -->|"cookie vault_session"| Nginx["Nginx web"]
  Nginx -->|"/api"| API["FastAPI"]
  Nginx -->|"X-Accel-Redirect"| Disk["downloads volume"]
  API --> Postgres["PostgreSQL"]
  API --> Redis["Redis"]
  API --> Disk
  Worker["yt-dlp worker"] --> Postgres
  Worker --> Redis
  Worker --> Disk
```

Nginx serves the UI, proxies `/api`, and delivers authorized files. PostgreSQL stores sessions, jobs, quotas, and history. Redis carries wakeup notices and live events. Media bytes stay on disk.

## Download flow

```mermaid
flowchart TD
  Paste["Paste a YouTube link"] --> Preview["POST /api/preview"]
  Preview --> Choose["Choose format, quality, and subtitles"]
  Choose --> Queue["POST /api/jobs"]
  Queue --> Worker["Worker downloads with yt-dlp"]
  Worker --> Subs["Save requested .vtt files"]
  Subs --> Done["Job marked done"]
  Done --> Library["File appears in the session library"]
```

A failed subtitle does not fail the video. Cancel deletes partial files. Retry requeues an error or cancelled job.

## Session, privacy, quotas, and expiry

```mermaid
flowchart TD
  Visit["Request to /api"] --> Cookie{"Valid vault_session?"}
  Cookie -->|No| Create["Create anonymous session"]
  Cookie -->|Yes| Renew["Renew the 7-day cookie"]
  Create --> Private["Jobs and files stay private to that session"]
  Renew --> Private
  Private --> Limits{"Under 20 per session and 40 per IP in 24 h?"}
  Limits -->|No| Reject["Refuse the new download"]
  Limits -->|Yes| Quota{"Storage quota available?"}
  Quota -->|No| Full["HTTP 507"]
  Quota -->|Yes| Store["Keep files for 7 days"]
  Store --> Cleanup["Worker deletes expired folders and frees quota"]
```

There is no login. Each visitor receives the HttpOnly cookie `vault_session` and only sees their own downloads. A job UUID does not open another session's file. Default quota: 50 GiB (`STORAGE_QUOTA_BYTES=53687091200`). When the platform is full, new downloads receive HTTP 507.

## Reliability

PostgreSQL is the source of truth for the queue, history, sessions, and quotas. Redis uses a persistent AOF list for work notices. If a notice is lost or consumed too early, the idle worker polls PostgreSQL again within about 5 seconds. Job claim is transactional with `SKIP LOCKED`. One worker per installation holds a session advisory lock. Interrupted jobs are requeued up to 3 attempts. Delivery is not exactly-once. Do not scale this version horizontally. One yt-dlp process runs at a time. History is paginated. Progress sums video and audio sizes.

## Coolify deploy

Production uses `deploy/docker-compose.yml`, not the local `compose.yaml`.

```mermaid
flowchart TD
  Repo["GitHub brunorafaeI/vyora-ytd main"] --> Coolify["Coolify app ytd"]
  Coolify --> Compose["deploy/docker-compose.yml"]
  Compose --> Web["web expose 80"]
  Compose --> API["api"]
  Compose --> Worker["worker"]
  Compose --> Migrate["migrate"]
  Compose --> Postgres["postgres volume"]
  Compose --> Redis["redis volume"]
  Compose --> Disk["downloads volume"]
  Web --> Domain["https://ytd.umbrsoft.com"]
```

Coolify settings, same pattern as Vyora Meet:

- Build pack: Docker Compose
- Base directory: `/deploy`
- Compose file: `/docker-compose.yml`
- Domain on `web` only: `https://ytd.umbrsoft.com`
- Required secret: `POSTGRES_PASSWORD`

Production flags in that Compose file: `COOKIE_SECURE=true`, `TRUST_PROXY=true`, `SENDFILE=true`. Do not publish Postgres, Redis, or the web port on the host. Traefik must overwrite `X-Forwarded-For` with the visitor IP. Nginx trusts that header only from private Docker hops.

The Coolify application is created only after `brunorafaeI/vyora-ytd` exists and is granted to the Coolify GitHub App. The first deploy is a separate step.

## Operations

`docker compose down` keeps volumes. Do not use `down -v` if history must stay. Update: `docker compose build --pull --no-cache && docker compose up -d`. Backup: `docker compose exec -T postgres pg_dump -U vault -d vault > vault.sql`, and copy `downloads` separately. Stop the worker first for a consistent backup. The frontend has a lockfile; the backend does not. Pin versions and digests for production. Use only authorized content and follow the platform terms.

## Tests

The backend needs ffmpeg, PostgreSQL, and Redis. Tests wipe the `downloads` table, so they use `TEST_DATABASE_URL` and never the application database.

```bash
cd backend && pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql://vault:vault@127.0.0.1:5432/vault_test TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest
cd ../frontend && npm ci && npm test
```

GitHub Actions runs both suites on every pull request.

## Data names

The database and user stay `vault`. Compose names volumes after the project folder. If you rename the folder, set `COMPOSE_PROJECT_NAME` in `.env` to the old name to keep the same data. There is no automatic import from the first version, which had no persistent history.
````

- [ ] **Step 2: Check the README**

```bash
python3 - <<'PY'
from pathlib import Path
text = Path('README.md').read_text()
assert text.startswith('# Vyora YTD')
assert text.count('```mermaid') == 4
assert 'youtube-downloader' not in text
assert 'Biblioteca' not in text
print('readme ok')
PY
```

Expected: `readme ok`.

- [ ] **Step 3: Commit only if the user asked**

Não criar commit neste passo, salvo pedido explícito.

---

### Task 4: Compose de produção e Dockerfiles da raiz

**Files:**
- Create: `.dockerignore`
- Create: `deploy/docker-compose.yml`
- Modify: `frontend/Dockerfile`
- Modify: `backend/Dockerfile`
- Modify: `compose.yaml`
- Modify: `.env.example`

**Interfaces:**
- Consumes: Dockerfiles atuais com contexto `./frontend` e `./backend`
- Produces: build a partir da raiz; Compose local inalterado no comportamento; Compose de produção para o Coolify

- [ ] **Step 1: Write a failing Compose config check**

```bash
test -f deploy/docker-compose.yml
```

Expected: FAIL, o arquivo ainda não existe.

- [ ] **Step 2: Point both Dockerfiles at the repository root**

`frontend/Dockerfile`:

```dockerfile
FROM node:22-alpine AS build
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
RUN npm run build
FROM nginx:alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
```

`backend/Dockerfile`:

```dockerfile
FROM denoland/deno:bin AS deno
FROM python:3.12-slim
COPY --from=deno /deno /usr/local/bin/deno
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app app
COPY backend/migrations migrations
RUN useradd -m -u 1000 vault
USER vault
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
```

`.dockerignore` na raiz:

```
.git
.worktrees
.superpowers
.env
downloads
frontend/node_modules
frontend/dist
backend/__pycache__
backend/.venv
backend/.pytest_cache
backend/tests
**/__pycache__
**/*.tsbuildinfo
```

- [ ] **Step 3: Keep local Compose working with the new Dockerfiles**

Em `compose.yaml`, trocar os três `build`:

```yaml
  web:
    build:
      context: .
      dockerfile: frontend/Dockerfile
```

```yaml
    build:
      context: .
      dockerfile: backend/Dockerfile
```

no âncora `x-backend`, e o mesmo bloco em `migrate`. Portas, bind `./downloads`, `COOKIE_SECURE` padrão `false` e o restante do Compose local permanecem.

- [ ] **Step 4: Write `deploy/docker-compose.yml`**

```yaml
# Production stack for Coolify. Build context is the repository root.
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: vault
      POSTGRES_USER: vault
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - vyora_ytd_pg:/var/lib/postgresql/data
    healthcheck:
      test: [CMD-SHELL, 'pg_isready -U vault -d vault']
      interval: 5s
      timeout: 3s
      retries: 20
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    command: [redis-server, --appendonly, 'yes', --maxmemory-policy, noeviction]
    volumes:
      - vyora_ytd_redis:/data
    healthcheck:
      test: [CMD, redis-cli, ping]
      interval: 5s
      timeout: 3s
      retries: 20
    restart: unless-stopped

  migrate:
    build:
      context: ..
      dockerfile: backend/Dockerfile
    environment:
      DATABASE_URL: postgresql://vault:${POSTGRES_PASSWORD}@postgres:5432/vault
    command: [python, -m, app.migrate]
    depends_on:
      postgres:
        condition: service_healthy

  api:
    build:
      context: ..
      dockerfile: backend/Dockerfile
    environment:
      DATABASE_URL: postgresql://vault:${POSTGRES_PASSWORD}@postgres:5432/vault
      REDIS_URL: redis://redis:6379/0
      COOKIE_SECURE: ${COOKIE_SECURE:-true}
      TRUST_PROXY: ${TRUST_PROXY:-true}
      SENDFILE: ${SENDFILE:-true}
      STORAGE_QUOTA_BYTES: ${STORAGE_QUOTA_BYTES:-53687091200}
      MIN_FREE_BYTES: ${MIN_FREE_BYTES:-1073741824}
      DEFAULT_RESERVE_BYTES: ${DEFAULT_RESERVE_BYTES:-1073741824}
    volumes:
      - vyora_ytd_downloads:/downloads
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    command: [uvicorn, app.main:app, --host, 0.0.0.0, --port, '8000', --timeout-graceful-shutdown, '5']
    restart: unless-stopped

  worker:
    build:
      context: ..
      dockerfile: backend/Dockerfile
    environment:
      DATABASE_URL: postgresql://vault:${POSTGRES_PASSWORD}@postgres:5432/vault
      REDIS_URL: redis://redis:6379/0
      COOKIE_SECURE: ${COOKIE_SECURE:-true}
      TRUST_PROXY: ${TRUST_PROXY:-true}
      SENDFILE: ${SENDFILE:-true}
      STORAGE_QUOTA_BYTES: ${STORAGE_QUOTA_BYTES:-53687091200}
      MIN_FREE_BYTES: ${MIN_FREE_BYTES:-1073741824}
      DEFAULT_RESERVE_BYTES: ${DEFAULT_RESERVE_BYTES:-1073741824}
    volumes:
      - vyora_ytd_downloads:/downloads
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
      migrate:
        condition: service_completed_successfully
    command: [python, -m, app.worker]
    stop_grace_period: 30s
    restart: unless-stopped

  web:
    build:
      context: ..
      dockerfile: frontend/Dockerfile
    expose:
      - "80"
    depends_on:
      - api
    volumes:
      - vyora_ytd_downloads:/downloads:ro
    restart: unless-stopped

volumes:
  vyora_ytd_pg:
  vyora_ytd_redis:
  vyora_ytd_downloads:
```

- [ ] **Step 5: Extend `.env.example`**

```
POSTGRES_PASSWORD=replace_with_random_alphanumeric_password
COOKIE_SECURE=false
TRUST_PROXY=false
SENDFILE=false
STORAGE_QUOTA_BYTES=53687091200
MIN_FREE_BYTES=1073741824
DEFAULT_RESERVE_BYTES=1073741824
```

Os padrões de produção ficam no Compose de `deploy/`. O exemplo local continua com os três flags em `false`.

- [ ] **Step 6: Validate both Compose files**

```bash
docker compose config >/tmp/local-compose.yml
POSTGRES_PASSWORD=replace_with_random_alphanumeric_password docker compose -f deploy/docker-compose.yml config >/tmp/prod-compose.yml
python3 - <<'PY'
from pathlib import Path
prod = Path('/tmp/prod-compose.yml').read_text()
assert '8080' not in prod
assert 'vyora_ytd_downloads' in prod
assert 'COOKIE_SECURE: "true"' in prod or "COOKIE_SECURE: 'true'" in prod or 'COOKIE_SECURE: true' in prod
print('compose ok')
PY
```

Expected: os dois `config` terminam com código 0; `compose ok`.

- [ ] **Step 7: Rebuild the local stack from the worktree images only after Task 5 starts verification**

Não reconstruir a `main` nesta tarefa. A verificação local da feature acontece na Task 5.

- [ ] **Step 8: Commit only if the user asked**

Não criar commit neste passo, salvo pedido explícito.

---

### Task 5: Verificação na aplicação

**Files:**
- Verify: `frontend/src/App.tsx`
- Verify: `README.md`
- Verify: `deploy/docker-compose.yml`

**Interfaces:**
- Consumes: Tasks 2–4 concluídas no worktree
- Produces: evidência de que a UI local mostra **Vyora YTD** e de que o Compose de produção é válido

- [ ] **Step 1: Run the full test suites**

```bash
cd frontend && npm test && npm run build
```

Rodar o comando padrão de backend com `python -m pytest`.

Expected: frontend e backend PASS.

- [ ] **Step 2: Rebuild the running stack from the worktree without moving main volumes**

O projeto Compose em execução continua `youtube-downloader`, para preservar `downloads/` e os volumes da `main`.

```bash
docker compose -p youtube-downloader build
docker compose -p youtube-downloader up -d
curl -fsS -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8080/
curl -fsS http://127.0.0.1:8080/api/health
```

Expected: HTTP 200 e `{"status":"ok"}`.

- [ ] **Step 3: Verify the visible name in the browser**

Abrir `http://127.0.0.1:8080/`. Confirmar:

- a aba mostra `Vyora YTD`
- o cabeçalho mostra `Vyora YTD`
- Downloads e Biblioteca continuam em português
- `http://127.0.0.1:8080/docs` mostra `Vyora YTD API`

- [ ] **Step 4: Confirm production Compose still has no host port**

```bash
POSTGRES_PASSWORD=replace_with_random_alphanumeric_password docker compose -f deploy/docker-compose.yml config | grep -E 'published|8080' || true
```

Expected: nenhuma porta `8080` publicada.

- [ ] **Step 5: Stop before git publish**

Não fazer commit, push, pull request, repositório novo nem aplicação Coolify até o usuário pedir.

---

### Task 6: Publicação, só depois do pedido do usuário

**Files:**
- None in the worktree beyond git metadata

**Interfaces:**
- Consumes: branch `feat/vyora-ytd` verificada
- Produces: pull request em `bdaseris/youtube-downloader`; depois, `brunorafaeI/vyora-ytd`; depois, aplicação Coolify `ytd`

Esta tarefa só começa quando o usuário pedir para salvar, enviar ou publicar.

- [ ] **Step 1: Commit and pull request on the current GitHub repository**

Commit na `feat/vyora-ytd`, push por SSH se o HTTPS falhar, pull request para `main` em `bdaseris/youtube-downloader`. Não atualizar a `main` local.

- [ ] **Step 2: Wait for remote validation**

Esperar o usuário validar o pull request no remoto e atualizar a `main` local.

- [ ] **Step 3: Create `brunorafaeI/vyora-ytd`**

Criar o repositório público a partir da `main` já validada, com o rename, o README e o Compose de produção.

- [ ] **Step 4: Wait for Coolify GitHub App access**

O usuário libera `brunorafaeI/vyora-ytd` no GitHub App do Coolify. Sem isso, parar e pedir essa liberação.

- [ ] **Step 5: Create the Coolify application without deploying**

Projeto **Vyora**, ambiente `production`, servidor Contabo, destino `coolify`:

- nome: `ytd`
- fonte: GitHub App, `brunorafaeI/vyora-ytd`, branch `main`
- build pack: `dockercompose`
- base directory: `/deploy`
- compose: `/docker-compose.yml`
- domínio de `web`: `https://ytd.umbrsoft.com`
- `POSTGRES_PASSWORD` gerada e gravada no Coolify, nunca no git

Não disparar o primeiro deploy. DNS de `ytd.umbrsoft.com` fica para o momento do deploy.
