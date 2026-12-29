import asyncio
import json

from app.repositories import jobs
from app.services import events


def test_changes_reach_the_stream(make_job):
    async def scenario():
        stream = events.stream()
        assert 'connected' in await anext(stream)
        key = await asyncio.to_thread(make_job)
        created = await asyncio.wait_for(anext(stream), 5)
        await asyncio.to_thread(jobs.request_cancel, key)
        cancelled = await asyncio.wait_for(anext(stream), 5)
        await stream.aclose()
        return key, created, cancelled

    key, created, cancelled = asyncio.run(scenario())
    assert created.startswith('event: job\n')
    payloads = [json.loads(e.split('data: ', 1)[1]) for e in (created, cancelled)]
    assert [p['id'] for p in payloads] == [str(key)] * 2
    assert [p['status'] for p in payloads] == ['queued', 'cancelled']


def test_jobs_work_without_redis(make_job, monkeypatch):
    import redis
    monkeypatch.setattr(events, '_client', redis.Redis(port=1, socket_connect_timeout=1))
    assert jobs.get(make_job())['status'] == 'queued'
