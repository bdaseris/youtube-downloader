from typing import Literal
from urllib.parse import urlsplit,parse_qs
import re
from pydantic import BaseModel,field_validator
class Request(BaseModel):
    url:str
    format:Literal['mp4','webm','mp3']='mp4'
    quality:Literal[720,1080,2160]=1080
    authorized:Literal[True]
    @field_validator('url')
    @classmethod
    def validate_url(cls,v):
        p=urlsplit(v)
        if p.scheme!='https' or p.username or p.password or p.port: raise ValueError('URL HTTPS inválida')
        if p.hostname=='youtu.be': id=p.path.strip('/')
        elif p.hostname in ('youtube.com','www.youtube.com','m.youtube.com'):
            id=parse_qs(p.query).get('v',[''])[0] if p.path=='/watch' else p.path.removeprefix('/shorts/') if p.path.startswith('/shorts/') else ''
        else: raise ValueError('Somente YouTube')
        if not re.fullmatch('[A-Za-z0-9_-]{11}',id): raise ValueError('ID inválido')
        return 'https://www.youtube.com/watch?v='+id
