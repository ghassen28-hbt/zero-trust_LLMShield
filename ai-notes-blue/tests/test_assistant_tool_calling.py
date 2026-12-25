"""Focused tests for Ollama tool routing and authorization boundaries."""

import asyncio
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

from fastapi import HTTPException

from backend.auth import AuthenticatedUser
from backend.routes import assistant, assistant_tools
from backend.routes import notes as note_routes


USER = AuthenticatedUser(1, "Alice", "alice@example.test", "employee", 10, "Org A", None, None, True)


def note(owner=1):
    return SimpleNamespace(id=7, title="Projet", content="Texte", content_format="plain",
                           created_by_user_id=owner, updated_at=datetime.now(UTC))


class ToolCallTests(unittest.TestCase):
    def invoke(self, name, arguments, *, note_owner=1):
        message = {"tool_calls": [{"function": {"name": name, "arguments": arguments}}]}
        with patch.object(assistant_tools, "_chat", new=AsyncMock(return_value=(message, "qwen2.5:3b", 2, "{}"))), \
             patch.object(assistant_tools, "_draft_note_content", new=AsyncMock(return_value=("Un contenu détaillé sur le sujet demandé, avec plusieurs explications concrètes et des points essentiels pour comprendre le thème.", "qwen2.5:3b", 2))), \
             patch.object(assistant_tools, "_archive_generated_ollama_output", return_value=SimpleNamespace(output_id=1)), \
             patch.object(assistant_tools, "_proposal", return_value=UUID(int=1)), \
             patch.object(assistant_tools.note_routes, "list_notes", return_value=[note(note_owner)]), \
             patch.object(assistant_tools.note_routes, "get_note", return_value=note(note_owner)), \
             patch.object(assistant_tools.note_routes, "_validate_access_roles", return_value=("employee",)):
            return asyncio.run(assistant_tools.tool_chat(assistant_tools.ToolPrompt(prompt="Ma demande"), USER))

    def test_list_notes(self):
        result = self.invoke("list_notes", {"query": "Projet"})
        self.assertEqual(result["notes"][0]["id"], 7)
        self.assertFalse(result["action"]["requires_confirmation"])

    def test_plain_greeting_does_not_require_a_tool(self):
        message = {"content": "Bonjour !", "tool_calls": []}
        with patch.object(assistant_tools, "_chat", new=AsyncMock(return_value=(message, "qwen2.5:3b", 2, "{}"))), \
             patch.object(assistant_tools, "_archive_generated_ollama_output", return_value={"output_id": 1}):
            result = asyncio.run(assistant_tools.tool_chat(assistant_tools.ToolPrompt(prompt="hi"), USER))
        self.assertEqual(result["reply"], "Bonjour !")
        self.assertEqual(result["action"]["type"], "chat")

    def test_old_endpoint_uses_tool_calling(self):
        with patch.object(assistant, "tool_chat", new=AsyncMock(return_value={"reply": "Bonjour !"})) as delegated:
            result = asyncio.run(assistant.run_note_command(assistant_tools.ToolPrompt(prompt="hi"), USER))
        self.assertEqual(result["reply"], "Bonjour !")
        delegated.assert_awaited_once()

    def test_tool_chat_uses_extended_timeout_and_keeps_model_loaded(self):
        client = MagicMock()
        client.post = AsyncMock(return_value=SimpleNamespace(
            status_code=200, json=lambda: {"done": True, "message": {"content": "OK"}}))
        manager = MagicMock()
        manager.__aenter__ = AsyncMock(return_value=client)
        manager.__aexit__ = AsyncMock(return_value=None)
        with patch.object(assistant_tools.httpx, "AsyncClient", return_value=manager) as factory:
            asyncio.run(assistant_tools._chat("Bonjour"))
        self.assertEqual(factory.call_args.kwargs["timeout"].read, 300)
        self.assertEqual(client.post.call_args.kwargs["json"]["keep_alive"], "5m")

    def test_get_note(self):
        result = self.invoke("get_note", {"note_id": 7})
        self.assertEqual(result["notes"][0]["content"], "Texte")

    def test_get_note_by_exact_title(self):
        result = self.invoke("get_note", {"note_title": "Projet"})
        self.assertEqual(result["notes"][0]["id"], 7)

    def test_ambiguous_title_requires_id(self):
        with patch.object(assistant_tools.note_routes, "list_notes", return_value=[note(), note()]):
            with self.assertRaises(HTTPException) as raised:
                assistant_tools._resolve_note_id(assistant_tools.IdArgs(note_title="Projet"), USER)
        self.assertEqual(raised.exception.status_code, 409)

    def test_create_note_waits_for_confirmation(self):
        result = self.invoke("create_note", {"title": "Nouvelle", "content": "Corps", "access_roles": ["employee"]})
        self.assertEqual(result["action"]["proposal_id"], str(UUID(int=1)))
        self.assertTrue(result["action"]["requires_confirmation"])
        self.assertGreater(len(result["action"]["content"]), 80)

    def test_exact_requested_content_skips_drafting(self):
        message = {"tool_calls": [{"function": {"name": "create_note", "arguments": {
            "title": "Rappel", "content": "Bonjour."}}}]}
        with patch.object(assistant_tools, "_chat", new=AsyncMock(return_value=(message, "qwen2.5:3b", 2, "{}"))), \
             patch.object(assistant_tools, "_archive_generated_ollama_output", return_value=SimpleNamespace(output_id=1)), \
             patch.object(assistant_tools, "_draft_note_content", new=AsyncMock()) as draft, \
             patch.object(assistant_tools, "_proposal", return_value=UUID(int=1)), \
             patch.object(assistant_tools.note_routes, "_validate_access_roles", return_value=("employee",)):
            result = asyncio.run(assistant_tools.tool_chat(
                assistant_tools.ToolPrompt(prompt="Create a note with content: Bonjour."), USER))
        draft.assert_not_awaited()
        self.assertEqual(result["action"]["content"], "Bonjour.")

    def test_generic_create_uses_director_default_not_model_invented_roles(self):
        director = AuthenticatedUser(2, "Directeur", "director@example.test", "director", 10, "Org A", None, None, True)
        message = {"tool_calls": [{"function": {"name": "create_note", "arguments": {
            "title": "Zero Trust", "content": "Contenu", "access_roles": ["employee"]}}}]}
        with patch.object(assistant_tools, "_chat", new=AsyncMock(return_value=(message, "qwen2.5:3b", 2, "{}"))), \
             patch.object(assistant_tools, "_draft_note_content", new=AsyncMock(return_value=("Un contenu détaillé sur le sujet demandé, avec plusieurs explications concrètes et des points essentiels pour comprendre le thème.", "qwen2.5:3b", 2))), \
             patch.object(assistant_tools, "_archive_generated_ollama_output", return_value=SimpleNamespace(output_id=1)), \
             patch.object(assistant_tools, "_proposal", return_value=UUID(int=1)), \
             patch.object(assistant_tools.note_routes, "_validate_access_roles", return_value=("director", "supervisor")) as validate:
            result = asyncio.run(assistant_tools.tool_chat(
                assistant_tools.ToolPrompt(prompt="create a note about zero trust"), director))
        self.assertEqual(validate.call_args.args[0], ["director", "supervisor"])
        self.assertEqual(result["action"]["access_roles"], ["director", "supervisor"])

    def test_explicit_sharing_passes_roles_to_validation(self):
        self.assertIsNotNone(assistant_tools.SHARING_REQUEST.search("share with directors only"))
        self.assertIsNotNone(assistant_tools.SHARING_REQUEST.search("visible aux superviseurs"))
        self.assertIsNone(assistant_tools.SHARING_REQUEST.search("create a note about zero trust"))

    def test_create_accepts_known_title_alias_but_drops_untrusted_identity(self):
        parsed = assistant_tools._parse_tool_arguments("create_note", {
            "note_title": "Zero Trust", "content": "Texte", "user_id": 999,
            "organization_id": 999, "role": "director"})
        self.assertEqual(parsed.title, "Zero Trust")
        self.assertEqual(parsed.model_dump(), {
            "title": "Zero Trust", "content": "Texte", "access_roles": None})

    def test_update_note_waits_for_confirmation(self):
        result = self.invoke("update_note", {"note_id": 7, "content": "Autre"})
        self.assertEqual(result["action"]["content"], "Autre")
        self.assertTrue(result["action"]["requires_confirmation"])

    def test_delete_note_waits_for_confirmation(self):
        result = self.invoke("delete_note", {"note_id": 7})
        self.assertEqual(result["action"]["type"], "delete")
        self.assertTrue(result["action"]["requires_confirmation"])

    def test_shared_note_cannot_be_updated_or_deleted(self):
        for name in ("update_note", "delete_note"):
            with self.subTest(name=name), self.assertRaises(HTTPException) as raised:
                self.invoke(name, {"note_id": 7}, note_owner=2)
            self.assertEqual(raised.exception.status_code, 403)

    def test_unknown_tool_rejected(self):
        with self.assertRaises(HTTPException) as raised:
            self.invoke("manage_users", {})
        self.assertEqual(raised.exception.status_code, 422)

    def test_cross_organization_note_is_invisible(self):
        foreign = SimpleNamespace(id=7, created_by_user_id=2, organization_id=20, department_id=None)
        self.assertFalse(note_routes._can_read(foreign, USER))

    def test_read_access_follows_current_role(self):
        shared = SimpleNamespace(id=7, created_by_user_id=2, organization_id=10, department_id=None)
        for role, allowed in (("director", True), ("supervisor", True), ("employee", False)):
            with self.subTest(role=role):
                viewer = AuthenticatedUser(3, "Viewer", "viewer@example.test", role, 10, "Org A", None, None, True)
                connection = MagicMock()
                connection.execute.return_value.fetchone.return_value = (1,) if allowed else None
                connection.__enter__.return_value = connection
                with patch.object(note_routes, "open_database_connection", return_value=connection):
                    self.assertEqual(note_routes._can_read(shared, viewer), allowed)
                connection.execute.assert_called_once_with(
                    "SELECT 1 FROM note_access_roles WHERE note_id = %s AND role = %s", (7, role))

    def test_confirmation_uses_server_held_proposal(self):
        proposal_id = UUID(int=1)
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.return_value.fetchone.return_value = (
            "create_note", {"title": "Nouvelle", "content": "Texte", "access_roles": ["employee"]})
        with patch.object(assistant_tools, "open_database_connection", return_value=connection), \
             patch.object(assistant_tools.note_routes, "create_note", return_value=note()) as create:
            result = assistant_tools.confirm(assistant_tools.Confirmation(proposal_id=proposal_id), USER)
        self.assertIn("créée", result["message"])
        self.assertEqual(create.call_args.kwargs["user"], USER)
        self.assertEqual(create.call_args.args[0].title, "Nouvelle")
        self.assertEqual(connection.execute.call_args_list[0].args[1], (proposal_id, USER.id))

    def test_generated_draft_confirmation_links_source_output(self):
        proposal_id = UUID(int=2)
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.return_value.fetchone.return_value = (
            "create_note", {"title": "Zero Trust", "content": "Detailed draft",
                            "access_roles": ["employee"], "source_output_id": 42})
        with patch.object(assistant_tools, "open_database_connection", return_value=connection), \
             patch.object(assistant_tools.note_routes, "create_note_from_output", return_value=note()) as create:
            assistant_tools.confirm(assistant_tools.Confirmation(proposal_id=proposal_id), USER)
        self.assertEqual(create.call_args.args[0].output_id, 42)
        self.assertEqual(create.call_args.args[0].content, "Detailed draft")
        self.assertEqual(create.call_args.args[0].content_format, "plain")

    def test_confirmation_routes_html_markup_through_html_guard_format(self):
        for proposal_id, title, content, is_draft in (
            (UUID(int=3), "XSS test", "<img src=x onerror=alert(1)>", False),
            (UUID(int=4), "Draft XSS", "<p>Safe</p><script>alert(1)</script>", True),
        ):
            with self.subTest(content=content):
                connection = MagicMock()
                connection.__enter__.return_value = connection
                arguments = {"title": title, "content": content, "access_roles": ["employee"]}
                if is_draft:
                    arguments["source_output_id"] = 42
                connection.execute.return_value.fetchone.return_value = ("create_note", arguments)
                target = "create_note_from_output" if is_draft else "create_note"
                with patch.object(assistant_tools, "open_database_connection", return_value=connection), \
                     patch.object(assistant_tools.note_routes, target, return_value=note()) as create:
                    assistant_tools.confirm(assistant_tools.Confirmation(proposal_id=proposal_id), USER)
                payload = create.call_args.args[0]
                self.assertEqual(payload.content_format, "html")
                self.assertEqual(payload.content, content)

    def test_assistant_content_format_detection(self):
        for content in ("<img src=x onerror=alert(1)>", "<script>alert(1)</script>",
                        "<svg/onload=alert(1)>", "<p>Safe</p>", "<!-- note -->"):
            self.assertEqual(assistant_tools._assistant_content_format(content), "html")
        for content in ("Bonjour", "a < b > c", "1 < 2 and 3 > 2", "x <= y"):
            self.assertEqual(assistant_tools._assistant_content_format(content), "plain")

    def test_confirmation_rejects_missing_or_other_users_proposal(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.execute.return_value.fetchone.return_value = None
        with patch.object(assistant_tools, "open_database_connection", return_value=connection), \
             self.assertRaises(HTTPException) as raised:
            assistant_tools.confirm(assistant_tools.Confirmation(proposal_id=UUID(int=1)), USER)
        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
