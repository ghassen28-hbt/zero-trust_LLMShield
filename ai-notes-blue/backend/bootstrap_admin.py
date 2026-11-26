"""Interactively create the initial organization director and claim legacy notes."""

from __future__ import annotations

import getpass
import re

from argon2 import PasswordHasher

from backend.db.connection import open_database_connection
from backend.db.initialize import initialize_database


def main() -> None:
    name = input("Nom de l’organisation : ").strip()
    full_name = input("Nom complet du directeur initial : ").strip()
    email = input("Adresse e-mail : ").strip().lower()
    if not name or not full_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit("Informations d’initialisation invalides.")
    password = getpass.getpass("Mot de passe initial (12 caractères min.) : ")
    confirmation = getpass.getpass("Confirmer le mot de passe : ")
    if len(password) < 12 or password != confirmation:
        raise SystemExit("Le mot de passe est trop court ou les confirmations diffèrent.")
    password_hash = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2).hash(password)
    with open_database_connection() as connection:
        existing = connection.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        if existing:
            raise SystemExit("Un utilisateur existe déjà; l’initialisation est refusée.")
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
    print("Compte directeur créé; les notes historiques lui sont attribuées en privé.")


if __name__ == "__main__":
    main()
