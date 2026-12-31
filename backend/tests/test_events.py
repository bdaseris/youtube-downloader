import asyncio
import json

from app.repositories import jobs
from app.services import events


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


def test_jobs_work_without_redis(make_job, monkeypatch):
    import redis
    monkeypatch.setattr(events, '_client', redis.Redis(port=1, socket_connect_timeout=1))
    assert jobs.get(make_job())['status'] == 'queued'


def test_heartbeat_survives_foreign_events(make_job, monkeypatch):
    from app.services.sessions import issue
    monkeypatch.setattr(events, 'HEARTBEAT', 0.3)
    _token, other = issue()

    async def scenario():
        stream = events.stream(other['id'])
        assert 'connected' in await anext(stream)

        async def flood():
            for _ in range(30):
                await asyncio.to_thread(make_job)
                await asyncio.sleep(0.05)

        flood_task = asyncio.create_task(flood())
        try:
            event = await asyncio.wait_for(anext(stream), 1.2)
        finally:
            flood_task.cancel()
            await stream.aclose()
        return event

    event = asyncio.run(scenario())
    assert event.startswith(':')
    assert 'event: job' not in event
