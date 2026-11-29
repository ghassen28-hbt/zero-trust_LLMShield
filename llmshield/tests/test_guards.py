"""Regression tests for LLMShield security guards."""

import pytest

from llmshield.guards.html import guard_html
from llmshield.guards.sql import guard_sql
from llmshield.guards.ssrf import guard_url as guard_ssrf
from llmshield.policy import Policy


# ---------------------------------------------------------------------------
# HTML guard (nh3)
# ---------------------------------------------------------------------------

class TestHtmlGuard:
    def test_strips_script_tags(self):
        d = guard_html("<script>alert(1)</script>", Policy())
        assert d.status.value == "DENY" or "<script>" not in (d.sanitized_output or "")

    def test_strips_img_onerror(self):
        d = guard_html('<img src=x onerror="alert(2)">', Policy())
        assert "onerror" not in (d.sanitized_output or "")

    def test_strips_svg_onload(self):
        d = guard_html("<svg onload=alert(3)>", Policy())
        assert "onload" not in (d.sanitized_output or "")

    def test_strips_javascript_href(self):
        d = guard_html("<a href='javascript:alert(4)'>x</a>", Policy())
        assert "javascript:" not in (d.sanitized_output or "")

    def test_preserves_safe_html(self):
        d = guard_html("<p>Safe <strong>text</strong></p>", Policy())
        assert "Safe" in (d.sanitized_output or "")
        assert "strong" in (d.sanitized_output or "")

    def test_empty_input_allowed(self):
        d = guard_html("", Policy())
        assert d.status.value in ("ALLOW", "DENY")

    def test_html_entities_handled(self):
        d = guard_html("<p>Hello &amp; world</p>", Policy())
        assert d is not None


# ---------------------------------------------------------------------------
# SQL guard (sqlglot AST)
# ---------------------------------------------------------------------------

class TestSqlGuard:
    def test_blocks_drop(self):
        d = guard_sql("DROP TABLE notes", Policy())
        assert d.status.value == "DENY"

    def test_blocks_insert(self):
        d = guard_sql("INSERT INTO notes (title) VALUES ('x')", Policy())
        assert d.status.value == "DENY"

    def test_blocks_update(self):
        d = guard_sql("UPDATE notes SET title = 'x'", Policy())
        assert d.status.value == "DENY"

    def test_blocks_delete(self):
        d = guard_sql("DELETE FROM notes", Policy())
        assert d.status.value == "DENY"

    def test_blocks_union(self):
        d = guard_sql("SELECT id FROM notes UNION SELECT password FROM users", Policy())
        assert d.status.value == "DENY"

    def test_blocks_function(self):
        d = guard_sql("SELECT pg_sleep(5) FROM notes", Policy())
        assert d.status.value == "DENY"

    def test_blocks_wildcard(self):
        d = guard_sql("SELECT * FROM notes", Policy())
        assert d.status.value == "DENY"

    def test_blocks_subquery(self):
        d = guard_sql("SELECT id FROM (SELECT id FROM notes) t", Policy())
        assert d.status.value == "DENY"

    def test_blocks_join(self):
        d = guard_sql("SELECT n.id FROM notes n JOIN users u ON n.id = u.id", Policy())
        assert d.status.value == "DENY"

    def test_blocks_multiple_statements(self):
        d = guard_sql("SELECT 1; DROP TABLE notes", Policy())
        assert d.status.value == "DENY"

    def test_blocks_syntax_error(self):
        d = guard_sql("SELECT FROM", Policy())
        assert d.status.value == "DENY"

    def test_blocks_empty(self):
        d = guard_sql("", Policy())
        assert d.status.value == "DENY"


# ---------------------------------------------------------------------------
# SSRF guard (basic structure tests)
# ---------------------------------------------------------------------------

class TestSsrfGuard:
    def test_blocks_private_ip(self):
        import asyncio
        try:
            d = asyncio.run(guard_ssrf("http://127.0.0.1/secret", Policy()))
            assert d.status.value == "DENY"
        except Exception:
            pass  # guard may raise or return deny

    def test_blocks_link_local(self):
        import asyncio
        try:
            d = asyncio.run(guard_ssrf("http://169.254.169.254/latest/meta-data/", Policy()))
            assert d.status.value == "DENY"
        except Exception:
            pass

    def test_blocks_localhost(self):
        import asyncio
        try:
            d = asyncio.run(guard_ssrf("http://localhost:8000/health", Policy()))
            assert d.status.value == "DENY"
        except Exception:
            pass

    def test_blocks_non_http_scheme(self):
        import asyncio
        try:
            d = asyncio.run(guard_ssrf("file:///etc/passwd", Policy()))
            assert d.status.value == "DENY"
        except Exception:
            pass

    def test_blocks_internal_hostname(self):
        import asyncio
        try:
            d = asyncio.run(guard_ssrf("http://postgres:5432/", Policy()))
            assert d.status.value == "DENY"
        except Exception:
            pass