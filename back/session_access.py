"""Browser-only editing credentials; a session ID in a URL is not a credential."""

from __future__ import annotations

import hmac
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from fastapi import HTTPException, Request, Response

from back.config import settings

_SESSION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _cookie_name() -> str:
    return "__Host-planable_session" if settings.production else "planable_session"


def session_not_found() -> HTTPException:
    return HTTPException(404, detail={"error_code": "SESSION_NOT_FOUND", "message": "세션을 찾을 수 없습니다."})


def session_expires_at(created_at: datetime) -> datetime:
    created = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    return created + timedelta(seconds=settings.session_ttl_seconds)


def _signed_value(session_id: str, expires: str) -> str:
    claim = f"{session_id}.{expires}"
    sig = hmac.new(settings.session_signing_key.get_secret_value().encode(), claim.encode(), sha256).hexdigest()
    return f"{claim}.{sig}"


def set_session_cookie(response: Response, session_id: str, created_at: datetime) -> None:
    expiry = session_expires_at(created_at)
    response.set_cookie(
        _cookie_name(),
        _signed_value(session_id, str(int(expiry.timestamp()))),
        max_age=max(0, int(expiry.timestamp() - time.time())),
        httponly=True,
        secure=settings.production,
        samesite="strict",
        path="/",
    )


def get_cookie_session_id(request: Request) -> str:
    value = request.cookies.get(_cookie_name(), "")
    if len(value) > 128 or not value.isascii():
        raise session_not_found()
    fields = value.split(".")
    if len(fields) != 3:
        raise session_not_found()
    session_id, expires, _ = fields
    if not _SESSION_ID.fullmatch(session_id) or not expires.isdecimal() or int(expires) <= time.time():
        raise session_not_found()
    if not hmac.compare_digest(value, _signed_value(session_id, expires)):
        raise session_not_found()
    return session_id


def require_session_access(request: Request, session_id: str) -> None:
    if not _SESSION_ID.fullmatch(session_id) or not hmac.compare_digest(get_cookie_session_id(request), session_id):
        raise session_not_found()


# Single-worker deployment. Use striped locks to serialize writes (including SSE)
# per session without retaining one lock for every draft ever created.
@asynccontextmanager
async def session_write_lock(request: Request, session_id: str):
    require_session_access(request, session_id)
    index = int(session_id[-2:], 16) % len(request.app.state.write_locks)
    async with request.app.state.write_locks[index]:
        yield


async def require_session_write_access(request: Request, session_id: str):
    async with session_write_lock(request, session_id):
        yield
