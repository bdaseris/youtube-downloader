"""Live job updates over Redis pub/sub.

Events are only a hint for the interface: PostgreSQL stays authoritative and
the browser polls whenever the stream is unavailable.
"""
import asyncio
import json

import redis
import redis.asyncio as aioredis
from fastapi.encoders import jsonable_encoder

from ..config import EVENTS, REDIS_URL

HEARTBEAT = 15
_client = redis.Redis.from_url(REDIS_URL, socket_connect_timeout=1, socket_timeout=1)


def publish(job):
    try:
        _client.publish(EVENTS, json.dumps(jsonable_encoder(job)))
    except redis.RedisError:
        pass


async def stream(session_id):
    client = aioredis.Redis.from_url(REDIS_URL, socket_connect_timeout=2)
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    wanted = str(session_id)
    try:
        await pubsub.subscribe(EVENTS)
        yield 'retry: 3000\n\n: connected\n\n'
        loop = asyncio.get_running_loop()
        last = loop.time()
        while True:
            message = await pubsub.get_message(timeout=1)
            if message:
                payload = json.loads(message['data'])
                if payload.get('session_id') != wanted:
                    if loop.time() - last >= HEARTBEAT:
                        yield ': ping\n\n'
                        last = loop.time()
                    continue
                payload.pop('session_id', None)
                yield f"event: job\ndata: {json.dumps(payload)}\n\n"
                last = loop.time()
            elif loop.time() - last >= HEARTBEAT:
                yield ': ping\n\n'
                last = loop.time()
    except redis.RedisError:
        return
    finally:
        await pubsub.aclose()
        await client.aclose()
