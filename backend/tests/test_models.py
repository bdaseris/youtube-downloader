import pytest
from pydantic import ValidationError

from app.models import Request

NORMAL = 'https://www.youtube.com/watch?v=abcdefghijk'


@pytest.mark.parametrize('url', [
    NORMAL, 'https://youtu.be/abcdefghijk?t=3', 'https://m.youtube.com/watch?list=x&v=abcdefghijk',
    'https://youtube.com/shorts/abcdefghijk', '  https://youtu.be/abcdefghijk ',
])
def test_accepted_urls_are_normalised(url):
    assert Request(url=url, authorized=True).url == NORMAL


@pytest.mark.parametrize('url', [
    'http://youtu.be/abcdefghijk', 'https://evil.com/watch?v=abcdefghijk', 'https://youtu.be/short',
    'https://user:pw@youtu.be/abcdefghijk', 'https://www.youtube.com/playlist?list=abc', 'texto',
])
def test_rejected_urls(url):
    with pytest.raises(ValidationError):
        Request(url=url, authorized=True)


@pytest.mark.parametrize('language', ['all', '.*', 'pt,en', '--exec', '../x', ''])
def test_subtitle_languages_cannot_be_patterns_or_options(language):
    with pytest.raises(ValidationError):
        Request(url=NORMAL, authorized=True, subtitles=[language])


def test_subtitles_are_unique_and_limited():
    assert Request(url=NORMAL, authorized=True, subtitles=['pt', 'pt', 'en']).subtitles == ['pt', 'en']
    with pytest.raises(ValidationError):
        Request(url=NORMAL, authorized=True, subtitles=['aa', 'bb', 'cc', 'dd', 'ee', 'ff'])


def test_authorization_is_required():
    with pytest.raises(ValidationError):
        Request(url=NORMAL, authorized=False)
