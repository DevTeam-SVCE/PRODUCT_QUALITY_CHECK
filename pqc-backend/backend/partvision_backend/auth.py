"""Authentication: password hashing, login sessions and the request dependency that protects API routes.

- Passwords: scrypt (Python standard library hashlib.scrypt, N=2^14, r=8, p=1, 16-byte salt), stored as
  "scrypt$N$r$p$salt_b64$hash_b64". Compared in constant time. No extra dependency.
- Sessions: a random 256-bit bearer token (secrets.token_urlsafe) is returned once at login; only its SHA-256 is
  stored (auth_sessions.token_hash). Sessions expire after settings.auth_session_hours and are revoked by logout.
- Brute force: after settings.auth_max_failed_logins failed logins for one e-mail within
  settings.auth_lockout_minutes, that e-mail is refused until the window passes (in-process counter; a restart
  clears it -- acceptable for a single-process deployment, documented as a limitation).
- Enforcement: require_user() returns the authenticated user, or None when settings.auth_required is False and no
  token was sent. An invalid or expired token is always refused (401), even when authentication is optional.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db.models import AuthSession, User
from .db.session import get_db_session
from .settings import Settings, get_settings

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt_b64), n=int(n), r=int(r),
                                p=int(p), dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    # SQLite returns naive datetimes; PostgreSQL returns aware ones
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def create_session(db: Session, user: User, settings: Settings) -> tuple[str, AuthSession]:
    token = secrets.token_urlsafe(32)
    session = AuthSession(user_id=user.id, token_hash=token_hash(token),
                          expires_at=utc_now() + timedelta(hours=settings.auth_session_hours))
    db.add(session)
    return token, session


def session_for_token(db: Session, token: str) -> AuthSession | None:
    """The live (not revoked, not expired) session of a bearer token, with an active user; else None."""
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash(token)))
    if row is None or row.revoked_at is not None or _aware(row.expires_at) <= utc_now():
        return None
    if row.user is None or not row.user.is_active:
        return None
    return row


class LoginThrottle:
    """Failed-login counter per e-mail within a sliding window (in-process)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def _recent(self, key: str, window_s: float) -> list[float]:
        now = time.monotonic()
        times = [t for t in self._failures.get(key, []) if now - t < window_s]
        self._failures[key] = times
        return times

    def locked(self, key: str, settings: Settings) -> bool:
        with self._lock:
            return len(self._recent(key, settings.auth_lockout_minutes * 60)) >= settings.auth_max_failed_logins

    def failed(self, key: str, settings: Settings) -> None:
        with self._lock:
            self._recent(key, settings.auth_lockout_minutes * 60).append(time.monotonic())

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


login_throttle = LoginThrottle()


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def require_user(request: Request, db: Session = Depends(get_db_session),
                 settings: Settings = Depends(get_settings)) -> User | None:
    """Route dependency. Raises 401 AUTHENTICATION_REQUIRED / INVALID_SESSION; returns the user or None."""
    from .api.v1.errors import APIError

    token = bearer_token(request)
    if token is None:
        if settings.auth_required:
            raise APIError(401, "AUTHENTICATION_REQUIRED", "Log in to use this endpoint.")
        return None
    row = session_for_token(db, token)
    if row is None:
        raise APIError(401, "INVALID_SESSION", "The session is invalid or has expired; log in again.")
    request.state.user_id = row.user_id
    return row.user
