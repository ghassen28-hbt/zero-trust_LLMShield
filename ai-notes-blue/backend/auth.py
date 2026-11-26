"""Authentication helpers for opaque PostgreSQL-backed sessions."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, Request, status

from backend.db import auth as auth_repository

password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2)
SESSION_COOKIE = "ai_notes_blue_session"
CSRF_COOKIE = "ai_notes_blue_csrf"
SESSION_TTL = timedelta(hours=8)


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    id: int
    full_name: str
    email: str
    role: str
    organization_id: int
    organization_name: str
    department_id: int | None
    department_name: str | None
    is_active: bool


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def get_session_material(request: Request) -> tuple[AuthenticatedUser, str] | None:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token or len(raw_token) > 256:
        return None
    result = auth_repository.get_session(digest(raw_token))
    if result is None:
        return None
    record, csrf_hash = result
    return (
        AuthenticatedUser(
            id=record.id, full_name=record.full_name, email=record.email,
            role=record.role, organization_id=record.organization_id,
            organization_name=record.organization_name,
            department_id=record.department_id,
            department_name=record.department_name, is_active=record.is_active,
        ),
        csrf_hash,
    )


def require_user(request: Request) -> AuthenticatedUser:
    material = get_session_material(request)
    if material is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentification requise.")
    return material[0]


def verify_csrf(request: Request) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"} or request.url.path == "/api/auth/login":
        return
    material = get_session_material(request)
    if material is None:
        return
    csrf_cookie = request.cookies.get(CSRF_COOKIE, "")
    csrf_header = request.headers.get("x-csrf-token", "")
    if (
        not csrf_cookie
        or not csrf_header
        or not hmac.compare_digest(csrf_cookie, csrf_header)
        or not hmac.compare_digest(digest(csrf_cookie), material[1])
    ):
        raise HTTPException(status_code=403, detail="Jeton CSRF invalide.")


def new_session(user_id: int) -> tuple[str, str, datetime]:
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + SESSION_TTL
    auth_repository.create_session(
        token_hash=digest(token), csrf_hash=digest(csrf),
        user_id=user_id, expires_at=expires_at,
    )
    return token, csrf, expires_at
