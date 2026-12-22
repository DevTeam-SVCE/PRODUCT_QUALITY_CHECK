"""Authentication routes: configuration, first-account bootstrap / registration, login, logout, current user.

All under /api/v1/auth and never themselves protected (GET /auth/me needs a valid session)."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ...auth import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    bearer_token,
    create_session,
    hash_password,
    login_throttle,
    normalize_email,
    require_user,
    session_for_token,
    utc_now,
    verify_password,
)
from ...db.models import User
from ...db.session import get_db_session
from ...settings import Settings, get_settings
from .errors import APIError
from .schemas import ErrorResponse

router = APIRouter(prefix="/auth", tags=["authentication"])
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{1,63}$")
DUMMY_HASH = hash_password("timing-equaliser-not-a-password")


class AuthConfig(BaseModel):
    auth_required: bool
    registration_open: bool = Field(description="True when POST /auth/register would accept a new account now.")
    has_users: bool


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = normalize_email(v)
        if not EMAIL.match(v):
            raise ValueError("not a valid e-mail address")
        return v


class Registration(Credentials):
    display_name: str | None = Field(default=None, max_length=200)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class UserInfo(BaseModel):
    id: str
    email: str
    display_name: str | None = None


class SessionResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: str
    user: UserInfo


def _user_info(user: User) -> UserInfo:
    return UserInfo(id=str(user.id), email=user.email, display_name=user.display_name)


def _has_users(db: Session) -> bool:
    return bool(db.scalar(select(func.count()).select_from(User)))


@router.get("/config", response_model=AuthConfig, summary="Whether login is required and registration open")
def auth_config(db: Session = Depends(get_db_session), settings: Settings = Depends(get_settings)) -> AuthConfig:
    has_users = _has_users(db)
    return AuthConfig(auth_required=settings.auth_required, has_users=has_users,
                      registration_open=settings.auth_allow_registration or not has_users)


@router.post("/register", response_model=SessionResponse, status_code=201,
             responses={403: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
             summary="Create an account (the first account always; others only when registration is enabled)")
def register(body: Registration, db: Session = Depends(get_db_session),
             settings: Settings = Depends(get_settings)) -> SessionResponse:
    if _has_users(db) and not settings.auth_allow_registration:
        raise APIError(403, "REGISTRATION_CLOSED",
                       "Registration is closed: ask an administrator to create your account.")
    user = User(email=body.email, display_name=(body.display_name or "").strip() or None,
                password_hash=hash_password(body.password), is_active=True)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise APIError(409, "EMAIL_ALREADY_REGISTERED", "An account with this e-mail address already exists.")
    token, row = create_session(db, user, settings)
    db.commit()
    return SessionResponse(access_token=token, expires_at=row.expires_at.isoformat(), user=_user_info(user))


@router.post("/login", response_model=SessionResponse,
             responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}}, summary="Log in")
def login(body: Credentials, db: Session = Depends(get_db_session),
          settings: Settings = Depends(get_settings)) -> SessionResponse:
    if login_throttle.locked(body.email, settings):
        raise APIError(429, "TOO_MANY_LOGIN_ATTEMPTS",
                       f"Too many failed logins for this account; try again in {settings.auth_lockout_minutes} minutes.")
    user = db.scalar(select(User).where(User.email == body.email))
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH) and user is not None \
        and user.is_active
    if not ok:
        login_throttle.failed(body.email, settings)
        raise APIError(401, "INVALID_CREDENTIALS", "E-mail address or password is incorrect.")
    login_throttle.succeeded(body.email)
    token, row = create_session(db, user, settings)
    db.commit()
    return SessionResponse(access_token=token, expires_at=row.expires_at.isoformat(), user=_user_info(user))


@router.post("/logout", status_code=204, summary="Revoke the current session")
def logout(request: Request, db: Session = Depends(get_db_session)) -> None:
    token = bearer_token(request)
    row = session_for_token(db, token) if token else None
    if row is not None:
        row.revoked_at = utc_now()
        db.commit()


@router.get("/me", response_model=UserInfo, responses={401: {"model": ErrorResponse}}, summary="Current user")
def me(user: User | None = Depends(require_user)) -> UserInfo:
    if user is None:
        raise APIError(401, "AUTHENTICATION_REQUIRED", "Not logged in.")
    return _user_info(user)
