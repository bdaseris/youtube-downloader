from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from scalar_fastapi import AgentScalarConfig, get_scalar_api_reference

from .api.jobs import router
from .config import SESSION_COOKIE
from .db import connect
from .services.sessions import resolve, set_cookie

app = FastAPI(
    title='Vyora YTD API',
    docs_url=None,
    redoc_url=None,
    openapi_url='/api/openapi.json',
    openapi_tags=[
        {'name': 'Preview', 'description': 'Inspect a video before creating a download.'},
        {'name': 'Jobs', 'description': 'Create, list, manage, and download session jobs.'},
        {'name': 'Events', 'description': 'Live job updates for the current session.'},
        {'name': 'Stats', 'description': 'Session usage and storage counters.'},
        {'name': 'Health', 'description': 'Service readiness.'},
    ],
)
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


@app.get('/api/health', tags=['Health'], summary='Check health')
def health():
    with connect() as c:
        c.execute('SELECT 1')
    return {'status': 'ok'}


@app.get('/api/docs', include_in_schema=False)
async def scalar_docs():
    return get_scalar_api_reference(
        openapi_url=app.openapi_url,
        title=app.title,
        agent=AgentScalarConfig(disabled=True),
        telemetry=False,
    )


@app.get('/docs', include_in_schema=False)
def docs_redirect():
    return RedirectResponse('/api/docs')


@app.get('/openapi.json', include_in_schema=False)
def openapi_redirect():
    return RedirectResponse('/api/openapi.json')
