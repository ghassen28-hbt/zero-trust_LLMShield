"""Security and API tests for guarded, text-only link previews."""

import asyncio
import socket
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import LinkPreviewSettings
from backend.main import app
from backend.routes import links as link_routes
from backend.services.link_preview import (
    LinkPreviewBlockedError,
    LinkPreviewData,
    preview_url,
    resolve_public_addresses,
)

SETTINGS = LinkPreviewSettings(
    allowed_domains=frozenset({"example.com", "www.example.com"}),
    timeout_seconds=2,
    max_response_bytes=4096,
    max_redirects=2,
)


async def public_resolver(hostname: str, port: int) -> tuple[str, ...]:
    assert hostname in SETTINGS.allowed_domains
    assert port in {80, 443}
    return ("93.184.216.34",)


def test_preview_uses_validated_ip_and_returns_inert_text() -> None:
    html = """
    <html><head>
      <title>Example &amp; documentation</title>
      <meta name="description" content="A safe description">
      <script>window.evil = true;</script>
    </head><body><h1>Readable heading</h1><p>Short excerpt.</p></body></html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "93.184.216.34"
        assert request.headers["connection"] == "close"
        assert request.headers["host"] == "example.com"
        assert request.extensions["sni_hostname"] == "example.com"
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=html,
        )

    preview = asyncio.run(
        preview_url(
            "https://example.com/docs#ignored",
            settings=SETTINGS,
            resolver=public_resolver,
            transport=httpx.MockTransport(handler),
        )
    )

    assert preview.final_url == "https://example.com/docs"
    assert preview.title == "Example & documentation"
    assert preview.description == "A safe description"
    assert preview.excerpt == "Readable heading Short excerpt."
    assert "window.evil" not in (preview.excerpt or "")


def test_disallowed_domain_is_rejected_before_dns_or_http() -> None:
    async def unexpected_resolver(_hostname: str, _port: int) -> tuple[str, ...]:
        raise AssertionError("DNS must not run for a blocked domain")

    with pytest.raises(LinkPreviewBlockedError, match="n’est pas autorisé"):
        asyncio.run(
            preview_url(
                "https://internal.example/secret",
                settings=SETTINGS,
                resolver=unexpected_resolver,
                transport=httpx.MockTransport(
                    lambda _request: pytest.fail("HTTP must not run")
                ),
            )
        )


def test_private_dns_result_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *_args, **_kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        ],
    )

    with pytest.raises(LinkPreviewBlockedError, match="interne ou réservée"):
        asyncio.run(resolve_public_addresses("example.com", 443))


def test_redirect_is_revalidated_against_allowlist() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://evil.example/"})

    with pytest.raises(LinkPreviewBlockedError, match="n’est pas autorisé"):
        asyncio.run(
            preview_url(
                "https://example.com/redirect",
                settings=SETTINGS,
                resolver=public_resolver,
                transport=httpx.MockTransport(handler),
            )
        )


def test_link_preview_api_maps_blocked_destination_to_403(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def blocked_preview(_url: str) -> LinkPreviewData:
        raise LinkPreviewBlockedError("Destination interdite.")

    monkeypatch.setattr(link_routes, "preview_url", blocked_preview)

    with TestClient(app) as client:
        response = client.post(
            "/api/links/preview",
            json={"url": "http://127.0.0.1/private"},
        )

    assert response.status_code == 403
    assert response.json() == {"detail": "Destination interdite."}


def test_link_preview_api_returns_text_only_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def successful_preview(url: str) -> LinkPreviewData:
        return LinkPreviewData(
            requested_url=url,
            final_url="https://example.com/",
            domain="example.com",
            title="Example",
            description="Documentation domain",
            excerpt="Safe text only.",
            site_name=None,
            content_type="text/html",
            status_code=200,
            fetched_at=datetime(2026, 11, 18, tzinfo=UTC),
            truncated=False,
        )

    monkeypatch.setattr(link_routes, "preview_url", successful_preview)

    with TestClient(app) as client:
        response = client.post(
            "/api/links/preview",
            json={"url": "https://example.com/"},
        )

    assert response.status_code == 200
    assert response.json()["title"] == "Example"
    assert response.json()["excerpt"] == "Safe text only."
