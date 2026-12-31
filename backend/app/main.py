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
