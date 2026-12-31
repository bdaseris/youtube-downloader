import os
from pathlib import Path


def _flag(name, default='false'):
    return os.getenv(name, default).lower() in ('1', 'true', 'yes')


DATABASE_URL = os.environ['DATABASE_URL']
REDIS_URL = os.getenv('REDIS_URL', 'redis://redis:6379/0')
DOWNLOADS = Path(os.getenv('DOWNLOADS_DIR', '/downloads'))
MIGRATIONS = Path(__file__).resolve().parent.parent / 'migrations'
QUEUE = 'vault:wakeup'
EVENTS = 'vault:events'
SESSION_COOKIE = 'vault_session'
SESSION_MAX_AGE = 604800
SESSION_TTL_DAYS = 7
SESSION_DOWNLOAD_LIMIT = 20
IP_DOWNLOAD_LIMIT = 40
FILE_TTL_DAYS = 7
COOKIE_SECURE = _flag('COOKIE_SECURE', 'false')
TRUST_PROXY = _flag('TRUST_PROXY', 'false')
SENDFILE = _flag('SENDFILE', 'false')
STORAGE_QUOTA_BYTES = int(os.getenv('STORAGE_QUOTA_BYTES', '53687091200'))
MIN_FREE_BYTES = int(os.getenv('MIN_FREE_BYTES', '1073741824'))
DEFAULT_RESERVE_BYTES = int(os.getenv('DEFAULT_RESERVE_BYTES', '1073741824'))
