import hashlib
import ipaddress
import secrets

from fastapi import Request, Response

from ..config import COOKIE_SECURE, SESSION_COOKIE, SESSION_MAX_AGE, TRUST_PROXY
from ..repositories import sessions


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def issue():
    token = new_token()
    return token, sessions.create(hash_token(token))


def resolve(token: str | None):
    if token:
        session = sessions.get_by_hash(hash_token(token))
        if session:
            sessions.touch(session['id'])
            return token, session, False
    token, session = issue()
    return token, session, True


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get('x-forwarded-for', '')
        first = forwarded.split(',')[0].strip()
        if first:
            try:
                ipaddress.ip_address(first)
                return first
            except ValueError:
                pass
    host = request.client.host if request.client else '127.0.0.1'
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        # Starlette TestClient uses the host name "testclient", which is not an inet.
        return '127.0.0.1'


def set_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token, max_age=SESSION_MAX_AGE, httponly=True,
        secure=COOKIE_SECURE, samesite='lax', path='/',
    )
