import shutil
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, Response, StreamingResponse

from ..config import DOWNLOADS, SENDFILE
from ..models import Format, JobIds, PreviewRequest, Request as DownloadRequest, Sort, Status
from ..repositories import jobs
from ..services import events, metadata
from ..services.archive import build_archive
from ..services.downloader import subtitle_path
from ..services.queue import notify
from ..services.sessions import client_ip

router = APIRouter(prefix='/api')


@router.post('/preview', tags=['Preview'], summary='Preview video')
def preview(req: PreviewRequest):
    try:
        return metadata.preview(req.url)
    except metadata.Busy as e:
        raise HTTPException(503, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@router.get('/events', tags=['Events'], summary='Stream live events')
async def live_events(request: Request):
    return StreamingResponse(events.stream(request.state.session['id']), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})


@router.get('/stats', tags=['Stats'], summary='Get session stats')
def stats(request: Request):
    return jobs.stats(request.state.session['id'])


@router.get('/jobs', tags=['Jobs'], summary='List jobs')
def listing(
    request: Request,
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
    items, total = jobs.list_jobs(limit, offset, request.state.session['id'], sort, q=q, status=status, format=format,
                                  since=since, until=until, subtitles=subtitles)
    response.headers['X-Total-Count'] = str(total)
    return items


@router.post('/jobs', status_code=202, tags=['Jobs'], summary='Create job')
def create(req: DownloadRequest, request: Request):
    try:
        key = jobs.create(req, metadata.cached(req.url), request.state.session['id'], client_ip(request))
    except ValueError as e:
        raise HTTPException(429, str(e))
    except OSError as e:
        raise HTTPException(507, str(e))
    notify()
    return {'id': key}


@router.get('/jobs/ids', tags=['Jobs'], summary='List job ids')
def job_ids(
    request: Request,
    q: str | None = Query(None, max_length=200),
    status: Annotated[list[Status] | None, Query()] = None,
    format: Annotated[list[Format] | None, Query()] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    subtitles: bool | None = None,
    sort: Sort = 'newest',
):
    ids, total = jobs.list_ids(
        request.state.session['id'], sort, q=q, status=status or ['done'], format=format,
        since=since, until=until, subtitles=subtitles,
    )
    return {'ids': ids, 'bytes': total}


@router.post('/jobs/delete', tags=['Jobs'], summary='Delete jobs')
def delete_jobs(body: JobIds, request: Request):
    if not body.ids:
        raise HTTPException(400, 'Selecione pelo menos um vídeo.')
    session_id = request.state.session['id']
    found = [jobs.get(key, session_id) for key in body.ids]
    if any(job is None or job['status'] != 'done' for job in found):
        raise HTTPException(404, 'Arquivo não encontrado')
    moved = []
    try:
        for key in body.ids:
            source = DOWNLOADS / str(key)
            target = DOWNLOADS / f'.trash-{key}'
            if not source.is_dir():
                raise HTTPException(404, 'Arquivo não encontrado')
            source.rename(target)
            moved.append((source, target))
        deleted = jobs.delete_done(body.ids, session_id)
        if deleted is None:
            raise RuntimeError('missing')
    except HTTPException:
        for source, target in moved:
            if target.exists() and not source.exists():
                target.rename(source)
        raise
    except Exception:
        for source, target in moved:
            if target.exists() and not source.exists():
                target.rename(source)
        raise HTTPException(500, 'Não foi possível remover os vídeos.')
    for _, target in moved:
        shutil.rmtree(target, ignore_errors=True)
    return {'deleted': deleted}


@router.post('/jobs/archive', tags=['Jobs'], summary='Download jobs archive')
def archive_jobs(body: JobIds, request: Request, background: BackgroundTasks):
    if not body.ids:
        raise HTTPException(400, 'Selecione pelo menos um vídeo.')
    ready = []
    for key in body.ids:
        job = jobs.get(key, request.state.session['id'])
        if not job or job['status'] != 'done' or not job['filename']:
            raise HTTPException(404, 'Arquivo não encontrado')
        inside(key, job['filename'])
        ready.append(job)
    if len(ready) == 1:
        path = inside(ready[0]['id'], ready[0]['filename'])
        return send_file(path, path.name)
    try:
        path = build_archive(ready)
    except OSError:
        raise HTTPException(500, 'Não foi possível preparar o download.')
    background.add_task(path.unlink, missing_ok=True)
    return FileResponse(path, filename='biblioteca.zip', media_type='application/zip')


@router.get('/jobs/{key}', tags=['Jobs'], summary='Get job')
def detail(key: UUID, request: Request):
    job = jobs.get(key, request.state.session['id'])
    if not job:
        raise HTTPException(404, 'Download não encontrado')
    return job


@router.post('/jobs/{key}/retry', status_code=202, tags=['Jobs'], summary='Retry job')
def retry(key: UUID, request: Request):
    session_id = request.state.session['id']
    if not jobs.get(key, session_id):
        raise HTTPException(404, 'Download não encontrado')
    try:
        retried = jobs.retry(key, session_id)
    except OSError as e:
        raise HTTPException(507, str(e))
    if not retried:
        raise HTTPException(409, 'Só é possível repetir downloads com erro ou cancelados')
    notify()
    return {'id': key}


@router.post('/jobs/{key}/cancel', status_code=202, tags=['Jobs'], summary='Cancel job')
def cancel(key: UUID, request: Request):
    session_id = request.state.session['id']
    if not jobs.get(key, session_id):
        raise HTTPException(404, 'Download não encontrado')
    if not jobs.request_cancel(key, session_id):
        raise HTTPException(409, 'Este download já terminou')
    return {'id': key}


def done_job(key, request: Request):
    job = jobs.get(key, request.state.session['id'])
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


@router.get('/jobs/{key}/file', tags=['Jobs'], summary='Download job file')
def file(key: UUID, request: Request):
    path = inside(key, done_job(key, request)['filename'])
    return send_file(path, path.name)


@router.get('/jobs/{key}/stream', tags=['Jobs'], summary='Stream job file')
def stream(key: UUID, request: Request):
    path = inside(key, done_job(key, request)['filename'])
    return send_file(path, path.name, inline=True)


@router.get('/jobs/{key}/thumbnail', tags=['Jobs'], summary='Get job thumbnail')
def thumbnail(key: UUID, request: Request):
    done_job(key, request)
    path = inside(key, 'thumbnail.jpg')
    return send_file(path, path.name, cache='private, max-age=86400')


@router.get('/jobs/{key}/subtitles/{language}', tags=['Jobs'], summary='Get job subtitle')
def subtitle(key: UUID, language: str, request: Request):
    job = done_job(key, request)
    if language not in job['subtitles']:
        raise HTTPException(404, 'Legenda não encontrada')
    path = inside(key, subtitle_path(DOWNLOADS / str(key), language).name)
    name = f"{job['filename'].rsplit('.', 1)[0]}.{language}.vtt"
    return send_file(path, name, media_type='text/vtt')
