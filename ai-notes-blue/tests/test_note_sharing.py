"""Role-specific sharing defaults and API enforcement."""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from backend.auth import AuthenticatedUser
from backend.routes import notes
from backend.schemas.notes import NoteCreate, NoteUpdate


ALL = ["director", "supervisor", "employee"]


def user(role: str) -> AuthenticatedUser:
    return AuthenticatedUser(1, "Test", "test@example.test", role, 10, "Org", None, None, True)


def policy_connection():
    connection = MagicMock()
    connection.__enter__.return_value = connection
    connection.execute.return_value.fetchone.return_value = ({role: ALL for role in ALL},)
    return connection


class SharingTests(unittest.TestCase):
    def test_creation_defaults(self):
        expected = {
            "director": ["director", "supervisor"],
            "supervisor": ["director", "supervisor"],
            "employee": ALL,
        }
        for role, roles in expected.items():
            with self.subTest(role=role):
                self.assertEqual(notes._roles_for_create(NoteCreate(title="T"), user(role)), roles)

    def test_director_choices(self):
        with patch.object(notes, "open_database_connection", return_value=policy_connection()):
            for roles in (["director"], ["director", "supervisor"], ALL):
                self.assertEqual(set(notes._validate_access_roles(roles, user("director"))), set(roles))
        for roles in ([], ["supervisor"], ["director", "employee"]):
            with self.subTest(roles=roles), self.assertRaises(HTTPException) as raised:
                notes._validate_access_roles(roles, user("director"))
            self.assertEqual(raised.exception.status_code, 422)

    def test_supervisor_choices(self):
        with patch.object(notes, "open_database_connection", return_value=policy_connection()):
            for roles in (["director", "supervisor"], ALL):
                self.assertEqual(set(notes._validate_access_roles(roles, user("supervisor"))), set(roles))
        for roles in ([], ["supervisor"], ["director", "employee"]):
            with self.subTest(roles=roles), self.assertRaises(HTTPException) as raised:
                notes._validate_access_roles(roles, user("supervisor"))
            self.assertEqual(raised.exception.status_code, 422)

    def test_employee_can_adjust_default(self):
        with patch.object(notes, "open_database_connection", return_value=policy_connection()):
            self.assertEqual(notes._validate_access_roles(["employee"], user("employee")), ("employee",))

    def test_update_passes_sharing_to_repository(self):
        now = datetime.now(UTC)
        note = SimpleNamespace(id=7, title="T", content="C", content_format="plain",
            created_at=now, updated_at=now, source_output_id=None,
            created_by_user_id=1, organization_id=10, department_id=None)
        with patch.object(notes, "_note_or_404", return_value=note), \
             patch.object(notes, "open_database_connection", return_value=policy_connection()), \
             patch.object(notes.note_repository, "update_note", return_value=note) as update:
            result = notes.update_note(7, NoteUpdate(title="T", content="C", content_format="plain",
                access_roles=["director", "supervisor", "employee"]), user("supervisor"))
        self.assertEqual(update.call_args.kwargs["access_roles"], tuple(ALL))
        self.assertEqual(result.access_roles, ALL)


if __name__ == "__main__":
    unittest.main()
