import shutil

from ..config import DEFAULT_RESERVE_BYTES, DOWNLOADS, MIN_FREE_BYTES, STORAGE_QUOTA_BYTES
from ..db import connect

FULL = 'Armazenamento da plataforma cheio. Novos downloads voltam quando houver espaço.'


def used_bytes(connection=None):
    sql = """SELECT
        coalesce(sum(filesize) FILTER (WHERE status='done'),0)::bigint
        + coalesce(sum(reserved_bytes) FILTER (WHERE status IN ('queued','running')),0)::bigint
        AS n FROM downloads"""
    if connection is None:
        with connect() as c:
            return c.execute(sql).fetchone()['n']
    return connection.execute(sql).fetchone()['n']


def usage():
    used = used_bytes()
    available = max(0, STORAGE_QUOTA_BYTES - used)
    free = shutil.disk_usage(DOWNLOADS).free
    blocked = used + DEFAULT_RESERVE_BYTES > STORAGE_QUOTA_BYTES or free < MIN_FREE_BYTES + DEFAULT_RESERVE_BYTES
    return {
        'limit_bytes': STORAGE_QUOTA_BYTES,
        'used_bytes': used,
        'available_bytes': available,
        'blocked': blocked,
    }


def ensure_space(connection):
    used = used_bytes(connection)
    free = shutil.disk_usage(DOWNLOADS).free
    if used + DEFAULT_RESERVE_BYTES > STORAGE_QUOTA_BYTES or free < MIN_FREE_BYTES + DEFAULT_RESERVE_BYTES:
        raise OSError(FULL)
