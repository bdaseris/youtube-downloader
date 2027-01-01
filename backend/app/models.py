import re
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, field_validator


def normalize_url(value: str) -> str:
    p = urlsplit(value.strip())
    if p.scheme != 'https' or p.username or p.password or p.port:
        raise ValueError('URL HTTPS inválida')
    if p.hostname == 'youtu.be':
        video_id = p.path.strip('/')
    elif p.hostname in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
        if p.path == '/watch':
            video_id = parse_qs(p.query).get('v', [''])[0]
        elif p.path.startswith('/shorts/'):
            video_id = p.path.removeprefix('/shorts/').strip('/')
        else:
            video_id = ''
    else:
        raise ValueError('Somente YouTube')
    if not re.fullmatch('[A-Za-z0-9_-]{11}', video_id):
        raise ValueError('ID inválido')
    return 'https://www.youtube.com/watch?v=' + video_id


def validate_language(value: str) -> str:
    # yt-dlp reads --sub-langs as regular expressions and "all" as a keyword,
    # so only plain language codes are accepted.
    if value == 'all' or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9-]{1,34}', value):
        raise ValueError('Idioma de legenda inválido')
    return value


Url = Annotated[str, AfterValidator(normalize_url)]
Language = Annotated[str, AfterValidator(validate_language)]
Status = Literal['queued', 'running', 'done', 'error', 'cancelled', 'expired']
Format = Literal['mp4', 'webm', 'mp3']
Sort = Literal['newest', 'oldest', 'title', 'largest', 'longest']


class PreviewRequest(BaseModel):
    url: Url


class JobIds(BaseModel):
    ids: list[UUID]


class Request(BaseModel):
    url: Url
    format: Format = 'mp4'
    quality: Literal[720, 1080, 2160] = 1080
    subtitles: list[Language] = Field(default_factory=list, max_length=5)
    authorized: Literal[True]

    @field_validator('subtitles')
    @classmethod
    def unique_subtitles(cls, value):
        return list(dict.fromkeys(value))
