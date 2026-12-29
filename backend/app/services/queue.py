import redis
from ..config import REDIS_URL,QUEUE
client=redis.Redis.from_url(REDIS_URL,socket_connect_timeout=2,socket_timeout=8)
def notify():
    try:
        with client.pipeline() as p: p.lpush(QUEUE,'wake').ltrim(QUEUE,0,99).execute()
    except redis.RedisError: pass # PostgreSQL remains authoritative

def wait():
    client.brpop(QUEUE,timeout=5)
