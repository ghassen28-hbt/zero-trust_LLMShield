"""PostgreSQL access for users, sessions, and login throttling."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from backend.db.connection import open_database_connection


@dataclass(frozen=True, slots=True)
class UserRecord:
    id: int
    full_name: str
    email: str
    password_hash: str
    role: str
    organization_id: int
    organization_name: str
    department_id: int | None
    department_name: str | None
    is_active: bool


def _user(row: tuple[Any, ...]) -> UserRecord:
    return UserRecord(
        id=int(row[0]), full_name=str(row[1]), email=str(row[2]),
        password_hash=str(row[3]), role=str(row[4]), organization_id=int(row[5]),
        organization_name=str(row[6]),
        department_id=None if row[7] is None else int(row[7]),
        department_name=None if row[8] is None else str(row[8]),
        is_active=bool(row[9]),
    )


USER_SELECT = """
SELECT users.id, users.full_name, users.email, users.password_hash,
       users.role, users.organization_id, organizations.name,
       users.department_id, departments.name, users.is_active
FROM users
JOIN organizations ON organizations.id = users.organization_id
LEFT JOIN departments ON departments.id = users.department_id
"""


def get_user_by_email(email: str) -> UserRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            USER_SELECT + " WHERE LOWER(users.email) = LOWER(%s)", (email,)
        ).fetchone()
    return None if row is None else _user(row)


def get_user_by_id(user_id: int) -> UserRecord | None:
    with open_database_connection() as connection:
        row = connection.execute(
            USER_SELECT + " WHERE users.id = %s", (user_id,)
        ).fetchone()
    return None if row is None else _user(row)


def create_session(
    *, token_hash: str, csrf_hash: str, user_id: int, expires_at: datetime
) -> None:
    with open_database_connection() as connection:
        connection.execute(
            """INSERT INTO auth_sessions (token_hash, csrf_hash, user_id, expires_at)
               VALUES (%s, %s, %s, %s)""",
            (token_hash, csrf_hash, user_id, expires_at),
        )


def get_session(token_hash: str) -> tuple[UserRecord, str] | None:
    with open_database_connection() as connection:
        row = connection.execute(
            USER_SELECT + """
            JOIN auth_sessions ON auth_sessions.user_id = users.id
            WHERE auth_sessions.token_hash = %s
              AND auth_sessions.expires_at > CURRENT_TIMESTAMP
              AND users.is_active
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            return None
        csrf_row = connection.execute(
            "SELECT csrf_hash FROM auth_sessions WHERE token_hash = %s",
            (token_hash,),
        ).fetchone()
    return (_user(row), str(csrf_row[0])) if csrf_row else None


def delete_session(token_hash: str) -> None:
    with open_database_connection() as connection:
        connection.execute("DELETE FROM auth_sessions WHERE token_hash = %s", (token_hash,))


def count_recent_attempts(attempt_key: str) -> int:
    with open_database_connection() as connection:
        connection.execute(
            "DELETE FROM login_attempts WHERE attempted_at < CURRENT_TIMESTAMP - INTERVAL '15 minutes'"
        )
        row = connection.execute(
            "SELECT COUNT(*) FROM login_attempts WHERE attempt_key = %s",
            (attempt_key,),
        ).fetchone()
    return int(row[0]) if row else 0


def record_login_attempt(attempt_key: str) -> None:
    with open_database_connection() as connection:
        connection.execute(
            "INSERT INTO login_attempts (attempt_key) VALUES (%s)", (attempt_key,)
        )


def clear_login_attempts(attempt_key: str) -> None:
    with open_database_connection() as connection:
        connection.execute("DELETE FROM login_attempts WHERE attempt_key = %s", (attempt_key,))


def get_management_permissions(user_id: int) -> tuple[bool, bool]:
    with open_database_connection() as connection:
        row = connection.execute(
            "SELECT can_manage_users, can_manage_sharing_policy FROM user_management_permissions WHERE user_id = %s",
            (user_id,),
        ).fetchone()
    return (bool(row[0]), bool(row[1])) if row else (False, False)
