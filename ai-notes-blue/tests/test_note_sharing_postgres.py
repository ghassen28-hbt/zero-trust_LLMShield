"""Optional PostgreSQL lifecycle check for note sharing."""

import unittest
from uuid import uuid4

from fastapi import HTTPException

from backend.auth import AuthenticatedUser
from backend.db.connection import open_database_connection
from backend.routes import notes
from backend.schemas.notes import NoteCreate, NoteUpdate


class SharingPostgresTests(unittest.TestCase):
    def test_role_visibility_and_updates(self):
        key = uuid4().hex
        organization_id = None
        try:
            with open_database_connection() as db:
                organization_id = db.execute(
                    "INSERT INTO organizations (name) VALUES (%s) RETURNING id",
                    (f"Sharing test {key}",),
                ).fetchone()[0]
                ids = {}
                for role in ("director", "supervisor", "employee"):
                    ids[role] = db.execute(
                        """INSERT INTO users (full_name, email, password_hash, role, organization_id)
                           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                        (role, f"{role}-{key}@example.test", "test-only", role, organization_id),
                    ).fetchone()[0]
            people = {
                role: AuthenticatedUser(ids[role], role, f"{role}-{key}@example.test",
                    role, organization_id, "Test", None, None, True)
                for role in ids
            }

            def can_read(note_id, role):
                try:
                    notes.get_note(note_id, user=people[role])
                    return True
                except HTTPException as exc:
                    if exc.status_code == 404:
                        return False
                    raise

            director = notes.create_note(NoteCreate(title="Plan", access_roles=["director"]), user=people["director"])
            self.assertTrue(can_read(director.id, "director"))
            self.assertFalse(can_read(director.id, "supervisor"))
            for roles, viewer in ((["director", "supervisor"], "supervisor"),
                                  (["director", "supervisor", "employee"], "employee")):
                director = notes.update_note(director.id, NoteUpdate(
                    title="Plan", content="", content_format="plain", access_roles=roles), user=people["director"])
                self.assertEqual(set(director.access_roles), set(roles))
                self.assertTrue(can_read(director.id, viewer))
            supervisor = notes.create_note(NoteCreate(title="Équipe"), user=people["supervisor"])
            self.assertEqual(set(supervisor.access_roles), {"director", "supervisor"})
            self.assertFalse(can_read(supervisor.id, "employee"))
            employee = notes.create_note(NoteCreate(title="Annonce"), user=people["employee"])
            self.assertEqual(set(employee.access_roles), {"director", "supervisor", "employee"})
            self.assertTrue(can_read(employee.id, "director"))
        finally:
            if organization_id is not None:
                with open_database_connection() as db:
                    db.execute("DELETE FROM notes WHERE organization_id = %s", (organization_id,))
                    db.execute("DELETE FROM users WHERE organization_id = %s", (organization_id,))
                    db.execute("DELETE FROM organizations WHERE id = %s", (organization_id,))


if __name__ == "__main__":
    unittest.main()
