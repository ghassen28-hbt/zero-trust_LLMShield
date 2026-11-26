"""Maintain the initial Red lab organization and its login account."""

import hashlib
import os

from backend.auth import hash_password
from backend.db.connection import open_database_connection


def main() -> None:
    password = os.getenv("RED_LAB_PASSWORD", "")
    if len(password) < 12 or password.startswith("CHANGE_ME"):
        raise SystemExit("Set a unique RED_LAB_PASSWORD in the Red .env file.")

    with open_database_connection() as connection:
        actor = connection.execute(
            "SELECT id, organization_id, password_hash FROM users WHERE email = 'lab@red.local'"
        ).fetchone()
        if actor is None:
            organization = connection.execute(
                "INSERT INTO organizations (name) VALUES ('Red Lab') RETURNING id"
            ).fetchone()
            actor = connection.execute(
                """INSERT INTO users (full_name, email, password_hash, role, organization_id)
                   VALUES ('Red Lab', 'lab@red.local', %s, 'director', %s)
                   RETURNING id, organization_id, password_hash""",
                (hash_password(password), organization[0]),
            ).fetchone()
        elif not actor[2]:
            connection.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(password), actor[0]),
            )

        connection.execute(
            """INSERT INTO user_management_permissions
               (user_id, can_manage_users, can_manage_sharing_policy)
               VALUES (%s, TRUE, TRUE)
               ON CONFLICT (user_id) DO UPDATE
               SET can_manage_users = TRUE, can_manage_sharing_policy = TRUE""",
            (actor[0],),
        )
        connection.execute(
            """UPDATE notes SET created_by_user_id = %s, organization_id = %s
               WHERE created_by_user_id IS NULL""",
            (actor[0], actor[1]),
        )
        for code, role in (("1111", "employee"), ("2222", "supervisor"), ("3333", "director")):
            connection.execute(
                """INSERT INTO user_invites
                   (token_hash, organization_id, role, created_by_user_id, expires_at)
                   VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP + INTERVAL '30 days')
                   ON CONFLICT (token_hash) DO NOTHING""",
                (hashlib.sha256(code.encode()).hexdigest(), actor[1], role, actor[0]),
            )


if __name__ == "__main__":
    main()
