"""Interactively create the initial organization director and claim legacy notes."""

from __future__ import annotations

import getpass
import re

from argon2 import PasswordHasher

from backend.db.connection import open_database_connection
from backend.db.initialize import initialize_database


def main() -> None:
    name = input("Organization name: ").strip()
    full_name = input("Full name of the initial director: ").strip()
    email = input("Email address : ").strip().lower()
    if not name or not full_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Invalid initialization details.")
    password = getpass.getpass("Initial password (12 characters min.): ")
    confirmation = getpass.getpass("Confirm le mot de passe : ")
    if len(password) < 12 or password != confirmation:
        raise SystemExit("The password is too short or the confirmations differ.")
    password_hash = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2).hash(password)
    with open_database_connection() as connection:
        existing = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        if existing:
            raise SystemExit("A user already exists; initialization is refused.")
        org = connection.execute(
            "INSERT INTO organizations (name) VALUES (%s) RETURNING id", (name,)
        ).fetchone()
        user = connection.execute(
            """INSERT INTO users (full_name, email, password_hash, role, organization_id)
               VALUES (%s, %s, %s, 'director', %s) RETURNING id""",
            (full_name, email, password_hash, org[0]),
        ).fetchone()
        connection.execute(
            """INSERT INTO user_management_permissions
               (user_id, can_manage_users, can_manage_sharing_policy)
               VALUES (%s, TRUE, TRUE)""",
            (user[0],),
        )
        connection.execute(
            "UPDATE notes SET created_by_user_id = %s, organization_id = %s WHERE created_by_user_id IS NULL",
            (user[0], org[0]),
        )
    print("Director account created; historical notes are privately assigned to it.")


if __name__ == "__main__":
    main()
