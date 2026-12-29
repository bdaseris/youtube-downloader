from fastapi import FastAPI
from .api.jobs import router
from .db import connect
app=FastAPI(title='Video Vault API')
app.include_router(router)
@app.get('/api/health')
def health():
    with connect() as c: c.execute('SELECT 1')
    return {'status':'ok'}
