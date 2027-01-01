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

Open http://localhost:8080. API docs: http://localhost:8080/api/docs. Logs: `docker compose logs -f worker api`. The `downloads` folder is persistent. From Windows Explorer, use `\\wsl.localhost`. If the repository lives on `/mnt/c`, adjust permissions as needed.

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

Production on Coolify uses the named volumes `vyora_ytd_pg`, `vyora_ytd_redis`, and `vyora_ytd_downloads`. Media is not stored in a host `downloads` folder. Update through Coolify. Backup must dump Postgres and copy the downloads volume. Stop the worker first for a consistent backup.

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
