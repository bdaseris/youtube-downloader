from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse, StreamingResponse

from ..config import DOWNLOADS
from ..models import Format, PreviewRequest, Request, Sort, Status
from ..repositories import jobs
from ..services import events, metadata
from ..services.downloader import subtitle_path
from ..services.queue import notify

router = APIRouter(prefix='/api')


@router.post('/preview')
def preview(req: PreviewRequest):
    try:
        return metadata.preview(req.url)
    except metadata.Busy as e:
        raise HTTPException(503, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@router.get('/events')
async def live_events():
    return StreamingResponse(events.stream(), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.get('/stats')
def stats():
    return jobs.stats()


@router.get('/jobs')
def listing(
    response: Response,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    q: str | None = Query(None, max_length=200),
    status: Annotated[list[Status] | None, Query()] = None,
    format: Annotated[list[Format] | None, Query()] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    subtitles: bool | None = None,
    sort: Sort = 'newest',
):
    items, total = jobs.list_jobs(limit, offset, sort, q=q, status=status, format=format,
                                  since=since, until=until, subtitles=subtitles)
    response.headers['X-Total-Count'] = str(total)
    return items


@router.post('/jobs', status_code=202)
def create(req: Request):
    try:
        key = jobs.create(req, metadata.cached(req.url))
    except ValueError as e:
        raise HTTPException(429, str(e))
    notify()
    return {'id': key}


@router.get('/jobs/{key}')
def detail(key: UUID):
    job = jobs.get(key)
    if not job:
        raise HTTPException(404, 'Download não encontrado')
    return job


@router.post('/jobs/{key}/retry', status_code=202)
def retry(key: UUID):
    if not jobs.retry(key):
        raise HTTPException(409, 'Só é possível repetir downloads com erro ou cancelados')
    notify()
    return {'id': key}


@router.post('/jobs/{key}/cancel', status_code=202)
def cancel(key: UUID):
    if not jobs.request_cancel(key):
        raise HTTPException(409, 'Este download já terminou')
    return {'id': key}


def done_job(key):
    job = jobs.get(key)
    if not job or job['status'] != 'done' or not job['filename']:
        raise HTTPException(404, 'Arquivo não encontrado')
    return job


def inside(key, name):
    """Resolve a file and refuse anything outside the job's own folder."""
    folder = (DOWNLOADS / str(key)).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or not path.is_file():
        raise HTTPException(404, 'Arquivo não encontrado')
    return path


@router.get('/jobs/{key}/file')
def file(key: UUID):
    path = inside(key, done_job(key)['filename'])
    return FileResponse(path, filename=path.name)


@router.get('/jobs/{key}/stream')
def stream(key: UUID):
    path = inside(key, done_job(key)['filename'])
    return FileResponse(path, filename=path.name, content_disposition_type='inline')


@router.get('/jobs/{key}/thumbnail')
def thumbnail(key: UUID):
    done_job(key)
    return FileResponse(inside(key, 'thumbnail.jpg'), headers={'Cache-Control': 'private, max-age=86400'})


@router.get('/jobs/{key}/subtitles/{language}')
def subtitle(key: UUID, language: str):
    job = done_job(key)
    if language not in job['subtitles']:
        raise HTTPException(404, 'Legenda não encontrada')
    path = inside(key, subtitle_path(DOWNLOADS / str(key), language).name)
    name = f"{job['filename'].rsplit('.', 1)[0]}.{language}.vtt"
    return FileResponse(path, media_type='text/vtt', filename=name)
