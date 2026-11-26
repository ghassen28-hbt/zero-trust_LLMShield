"""Login, logout, profile, and organization user administration."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.auth import (
    CSRF_COOKIE,
    SESSION_COOKIE,
    digest,
    get_session_material,
    new_session,
    require_user,
    verify_password,
)
from backend.db import auth as auth_repository
from backend.db.connection import open_database_connection

router = APIRouter(prefix="/api/auth", tags=["authentication"])
ROLES = ("director", "supervisor", "employee")


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("Adresse e-mail invalide.")
        return normalized


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=1024)
    role: str
    department_id: int | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("Adresse e-mail invalide.")
        return normalized


class InviteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str
    department_id: int | None = None


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invite_code: str = Field(min_length=4, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=1024)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
            raise ValueError("Adresse e-mail invalide.")
        return normalized


def _attempt_key(email: str, client_host: str) -> str:
    return hashlib.sha256(f"{email.casefold()}\0{client_host}".encode()).hexdigest()


def _set_session_cookies(response: Response, request: Request, token: str, csrf: str, expires_at) -> None:
    secure = request.url.scheme == "https"
    max_age = max(0, int((expires_at.timestamp() - __import__("time").time())))
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True,
        secure=secure, samesite="lax", path="/",
    )
    response.set_cookie(
        CSRF_COOKIE, csrf, max_age=max_age, httponly=False,
        secure=secure, samesite="strict", path="/",
    )


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response) -> dict[str, object]:
    client_host = request.client.host if request.client else "unknown"
    key = _attempt_key(str(payload.email), client_host)
    if auth_repository.count_recent_attempts(key) >= 8:
        raise HTTPException(status_code=429, detail="Trop de tentatives. Réessayez dans 15 minutes.")
    user = auth_repository.get_user_by_email(str(payload.email))
    if user is None or not user.is_active or not verify_password(user.password_hash, payload.password):
        auth_repository.record_login_attempt(key)
        raise HTTPException(status_code=401, detail="Identifiants incorrects.")
    auth_repository.clear_login_attempts(key)
    token, csrf, expires_at = new_session(user.id)
    _set_session_cookies(response, request, token, csrf, expires_at)
    return {"id": user.id, "full_name": user.full_name, "role": user.role}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        auth_repository.delete_session(digest(token))
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/me")
def current_profile(request: Request) -> dict[str, object]:
    user = require_user(request)
    can_manage, can_manage_policy = auth_repository.get_management_permissions(user.id)
    return {
        "id": user.id, "full_name": user.full_name, "email": user.email,
        "role": user.role, "organization_id": user.organization_id,
        "organization_name": user.organization_name,
        "department_id": user.department_id,
        "department_name": user.department_name,
        "can_manage_users": can_manage,
        "can_manage_sharing_policy": can_manage_policy,
    }


@router.get("/csrf")
def csrf_token(request: Request) -> dict[str, str]:
    material = get_session_material(request)
    if material is None:
        raise HTTPException(status_code=401, detail="Authentification requise.")
    token = request.cookies.get(CSRF_COOKIE, "")
    if not token or not hmac.compare_digest(digest(token), material[1]):
        raise HTTPException(status_code=403, detail="Jeton CSRF invalide.")
    return {"csrf_token": token}


@router.get("/users")
def list_users(request: Request) -> list[dict[str, object]]:
    user = require_user(request)
    can_manage, _ = auth_repository.get_management_permissions(user.id)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Gestion des utilisateurs non autorisée.")
    with open_database_connection() as connection:
        rows = connection.execute(
            """SELECT users.id, users.full_name, users.email, users.role,
                      users.department_id, departments.name, users.is_active
               FROM users LEFT JOIN departments ON departments.id = users.department_id
               WHERE users.organization_id = %s ORDER BY users.full_name""",
            (user.organization_id,),
        ).fetchall()
    return [dict(id=row[0], full_name=row[1], email=row[2], role=row[3],
                 department_id=row[4], department_name=row[5], is_active=row[6]) for row in rows]


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, request: Request) -> dict[str, object]:
    from backend.auth import hash_password

    actor = require_user(request)
    can_manage, _ = auth_repository.get_management_permissions(actor.id)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Gestion des utilisateurs non autorisée.")
    if payload.role not in ROLES:
        raise HTTPException(status_code=422, detail="Rôle invalide.")
    if payload.department_id is not None:
        with open_database_connection() as connection:
            valid_department = connection.execute(
                "SELECT 1 FROM departments WHERE id = %s AND organization_id = %s",
                (payload.department_id, actor.organization_id),
            ).fetchone()
        if valid_department is None:
            raise HTTPException(status_code=422, detail="Département invalide.")
    try:
        with open_database_connection() as connection:
            row = connection.execute(
                """INSERT INTO users (full_name, email, password_hash, role,
                                      organization_id, department_id)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, full_name, email, role""",
                (payload.full_name.strip(), str(payload.email).lower(), hash_password(payload.password),
                 payload.role, actor.organization_id, payload.department_id),
            ).fetchone()
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "23505":
            raise HTTPException(status_code=409, detail="Cette adresse e-mail existe déjà.") from exc
        raise
    return {"id": row[0], "full_name": row[1], "email": row[2], "role": row[3]}


@router.post("/invites", status_code=201)
def create_invite(payload: InviteCreate, request: Request) -> dict[str, object]:
    actor = require_user(request)
    can_manage, _ = auth_repository.get_management_permissions(actor.id)
    if not can_manage:
        raise HTTPException(status_code=403, detail="Gestion des utilisateurs non autorisée.")
    if payload.role not in ROLES:
        raise HTTPException(status_code=422, detail="Rôle invalide.")
    if payload.department_id is not None:
        with open_database_connection() as connection:
            valid = connection.execute(
                "SELECT 1 FROM departments WHERE id = %s AND organization_id = %s",
                (payload.department_id, actor.organization_id),
            ).fetchone()
        if valid is None:
            raise HTTPException(status_code=422, detail="Département invalide.")
    invite_code = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=7)
    with open_database_connection() as connection:
        connection.execute(
            """INSERT INTO user_invites
               (token_hash, organization_id, department_id, role, created_by_user_id, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (digest(invite_code), actor.organization_id, payload.department_id,
             payload.role, actor.id, expires_at),
        )
    return {"invite_code": invite_code, "signup_url": "/signup", "expires_at": expires_at}


@router.post("/signup", status_code=201)
def signup(payload: SignupRequest, request: Request, response: Response) -> dict[str, object]:
    from backend.auth import hash_password

    with open_database_connection() as connection:
        invite = connection.execute(
            """SELECT organization_id, department_id, role
               FROM user_invites
               WHERE token_hash = %s AND consumed_at IS NULL
                 AND expires_at > CURRENT_TIMESTAMP
               FOR UPDATE""",
            (digest(payload.invite_code),),
        ).fetchone()
        if invite is None:
            raise HTTPException(status_code=400, detail="Invitation invalide ou expirée.")
        try:
            new_user = connection.execute(
                """INSERT INTO users (full_name, email, password_hash, role,
                                      organization_id, department_id)
                   VALUES (%s, %s, %s, %s, %s, %s)
                   RETURNING id, full_name, role""",
                (payload.full_name.strip(), payload.email, hash_password(payload.password),
                 invite[2], invite[0], invite[1]),
            ).fetchone()
        except Exception as exc:
            if getattr(exc, "sqlstate", None) == "23505":
                raise HTTPException(status_code=409, detail="Cette adresse e-mail possède déjà un compte.") from exc
            raise
        connection.execute(
            "UPDATE user_invites SET consumed_at = CURRENT_TIMESTAMP WHERE token_hash = %s",
            (digest(payload.invite_code),),
        )
    token, csrf, expires_at = new_session(int(new_user[0]))
    _set_session_cookies(response, request, token, csrf, expires_at)
    return {"id": new_user[0], "full_name": new_user[1], "role": new_user[2]}
