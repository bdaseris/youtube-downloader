from uuid import UUID
from fastapi import APIRouter,HTTPException,Query
from fastapi.responses import FileResponse
from ..models import Request
from ..repositories import jobs
from ..services.queue import notify
from ..config import DOWNLOADS
router=APIRouter(prefix='/api')
@router.get('/jobs')
def listing(limit:int=Query(50,ge=1,le=100),offset:int=Query(0,ge=0)):
    return jobs.list_jobs(limit,offset)
@router.post('/jobs',status_code=202)
def create(req:Request):
    try: key=jobs.create(req)
    except ValueError as e: raise HTTPException(429,str(e))
    notify(); return {'id':key}
@router.post('/jobs/{key}/retry',status_code=202)
def retry(key:UUID):
    if not jobs.retry(key): raise HTTPException(409,'Download não está em erro')
    notify(); return {'id':key}
@router.get('/jobs/{key}/file')
def file(key:UUID):
    j=jobs.get(key)
    if not j or j['status']!='done' or not j['filename']: raise HTTPException(404)
    folder=(DOWNLOADS/str(key)).resolve(); p=(folder/j['filename']).resolve()
    if p.parent!=folder or not p.is_file(): raise HTTPException(404)
    return FileResponse(p,filename=p.name)
