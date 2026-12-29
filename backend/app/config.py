import os
from pathlib import Path
DATABASE_URL=os.environ['DATABASE_URL']
REDIS_URL=os.getenv('REDIS_URL','redis://redis:6379/0')
DOWNLOADS=Path('/downloads')
QUEUE='vault:wakeup'
