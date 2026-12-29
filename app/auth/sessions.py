"""Our own sign-in session, after Google's token was checked.

Why not keep using Google's token? It expires after ~1 hour, and we want to
decide ourselves when a sign-in ends (sign out = delete our session row).

The session is a random token in a cookie:
- httpOnly: JavaScript can't read it, so an XSS bug can't steal it
- Secure: sent over HTTPS only
- SameSite=Lax: not sent with POSTs from other websites (protects against CSRF)
- Path=/api: only sent to the API, not with every page and image

The database keeps only the token's SHA-256 hash: someone who reads the table
can't use the hashes as cookies.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response

from app.auth import repository
from app.auth.schemas import User
from app.core.config import settings
from app.core.db import DbSession

COOKIE_NAME = "nzdata_session"
COOKIE_PATH = "/api"


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def start_session(db: DbSession, response: Response, user_id: int, app: str) -> None:
    """Creates the session row and puts its token in the response's cookie."""
    token = secrets.token_urlsafe(32)  # 256 random bits: impossible to guess
    expires_at = datetime.now(UTC) + timedelta(days=settings.session_days)
    repository.create_session(db, user_id, app, hash_token(token), expires_at)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_days * 24 * 3600,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


def end_session(db: DbSession, request: Request, response: Response) -> None:
    """Deletes this browser's session (if any) and its cookie."""
    token = request.cookies.get(COOKIE_NAME)
    if token:
        repository.delete_session(db, hash_token(token))
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


def optional_user(request: Request, db: DbSession) -> User | None:
    """FastAPI dependency: the signed-in user, or None (no cookie, unknown or
    expired session). For endpoints that work for everyone but show more to a
    signed-in user."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    row = repository.user_by_session(db, hash_token(token))
    return User(**row) if row else None


OptionalUser = Annotated[User | None, Depends(optional_user)]


def current_user(user: OptionalUser) -> User:
    """FastAPI dependency: the signed-in user, or 401 (for endpoints that need
    one, e.g. writing a comment later)."""
    if user is None:
        raise HTTPException(401, "Sign in first")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
