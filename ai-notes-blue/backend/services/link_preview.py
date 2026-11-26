"""Guarded, text-only previews for public web destinations."""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from backend.config import LinkPreviewSettings, get_link_preview_settings

Resolver = Callable[[str, int], Awaitable[tuple[str, ...]]]
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml", "text/plain"}
USER_AGENT = "AI-Notes-Link-Preview/0.2"


class LinkPreviewError(RuntimeError):
    """Base class for safe, user-facing preview failures."""


class LinkPreviewBlockedError(LinkPreviewError):
    """Raised before connecting to a destination that fails policy."""


class LinkPreviewFetchError(LinkPreviewError):
    """Raised when an allowed destination cannot be retrieved."""


class LinkPreviewTimeoutError(LinkPreviewFetchError):
    """Raised when the bounded request exceeds its deadline."""


class LinkPreviewContentError(LinkPreviewError):
    """Raised when a response cannot be represented as an inert text preview."""


@dataclass(frozen=True, slots=True)
class LinkPreviewData:
    """Text-only metadata returned to the API layer."""

    requested_url: str
    final_url: str
    domain: str
    title: str
    description: str | None
    excerpt: str | None
    site_name: str | None
    content_type: str
    status_code: int
    fetched_at: datetime
    truncated: bool


class _PreviewHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.description: str | None = None
        self.site_name: str | None = None
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self._in_title = False
        self._ignored_depth = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        normalized_tag = tag.lower()
        if normalized_tag in {"script", "style", "noscript", "template"}:
            self._ignored_depth += 1
            return
        if normalized_tag == "title":
            self._in_title = True
            return
        if normalized_tag != "meta":
            return

        attributes = {key.lower(): value for key, value in attrs if value is not None}
        key = (attributes.get("name") or attributes.get("property") or "").lower()
        content = attributes.get("content", "").strip()
        if not content:
            return
        if key in {"description", "og:description", "twitter:description"}:
            self.description = self.description or content
        elif key == "og:site_name":
            self.site_name = self.site_name or content

    def handle_endtag(self, tag: str) -> None:
        normalized_tag = tag.lower()
        if normalized_tag in {"script", "style", "noscript", "template"}:
            self._ignored_depth = max(0, self._ignored_depth - 1)
        elif normalized_tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._ignored_depth:
            return
        value = data.strip()
        if not value:
            return
        if self._in_title:
            self.title_parts.append(value)
        else:
            self.text_parts.append(value)


def _collapse_text(value: str, limit: int) -> str:
    collapsed = re.sub(r"\s+", " ", value).strip()
    if len(collapsed) <= limit:
        return collapsed
    return f"{collapsed[: limit - 1].rstrip()}…"


def _normalize_url(url: str, settings: LinkPreviewSettings) -> tuple[str, str, int]:
    if len(url) > 2048:
        raise LinkPreviewBlockedError("L’URL dépasse la longueur autorisée.")

    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise LinkPreviewBlockedError("Utilisez une URL HTTP ou HTTPS complète.")
    if parsed.username is not None or parsed.password is not None:
        raise LinkPreviewBlockedError("Les identifiants intégrés à l’URL sont refusés.")

    try:
        hostname = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
        port = parsed.port
    except (UnicodeError, ValueError) as exc:
        raise LinkPreviewBlockedError("Le domaine ou le port de l’URL est invalide.") from exc

    if settings.allowed_domains and hostname not in settings.allowed_domains:
        raise LinkPreviewBlockedError(
            f"Le domaine « {hostname} » n’est pas autorisé par la configuration."
        )

    default_port = 443 if parsed.scheme.lower() == "https" else 80
    effective_port = port or default_port
    if effective_port != default_port:
        raise LinkPreviewBlockedError(
            "Seuls les ports HTTP et HTTPS standards sont autorisés."
        )

    netloc = hostname if port is None else f"{hostname}:{port}"
    normalized = urlunsplit(
        (
            parsed.scheme.lower(),
            netloc,
            parsed.path or "/",
            parsed.query,
            "",
        )
    )
    return normalized, hostname, effective_port


async def resolve_public_addresses(hostname: str, port: int) -> tuple[str, ...]:
    """Resolve once and reject every non-global address before connecting."""

    try:
        rows = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            port,
            type=socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise LinkPreviewFetchError("Le domaine ne peut pas être résolu.") from exc

    addresses = tuple(dict.fromkeys(str(row[4][0]) for row in rows))
    if not addresses:
        raise LinkPreviewFetchError("Le domaine ne renvoie aucune adresse.")

    for address in addresses:
        try:
            parsed_address = ipaddress.ip_address(address)
        except ValueError as exc:
            raise LinkPreviewBlockedError(
                "La résolution DNS a renvoyé une adresse invalide."
            ) from exc
        if not parsed_address.is_global:
            raise LinkPreviewBlockedError(
                "La destination résout vers une adresse privée, locale ou réservée."
            )
    return addresses


def _pinned_url(original_url: str, address: str) -> str:
    parsed = urlsplit(original_url)
    ip = ipaddress.ip_address(address)
    host = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
    return urlunsplit((parsed.scheme, host, parsed.path, parsed.query, ""))


def _host_header(hostname: str, port: int, scheme: str) -> str:
    default_port = 443 if scheme == "https" else 80
    return hostname if port == default_port else f"{hostname}:{port}"


def _decode_body(body: bytes, content_type_header: str) -> str:
    charset_match = re.search(
        r"charset\s*=\s*[\"']?([^;\s\"']+)",
        content_type_header,
        re.I,
    )
    charset = charset_match.group(1) if charset_match else "utf-8"
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _parse_preview(
    *,
    body: bytes,
    content_type: str,
    content_type_header: str,
    hostname: str,
) -> tuple[str, str | None, str | None, str | None]:
    text = _decode_body(body, content_type_header)
    if content_type == "text/plain":
        excerpt = _collapse_text(text, 400)
        return hostname, None, excerpt or None, None

    parser = _PreviewHTMLParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception as exc:
        raise LinkPreviewContentError("Le document HTML est illisible.") from exc

    title = _collapse_text(" ".join(parser.title_parts), 300) or hostname
    description = (
        _collapse_text(parser.description, 500) if parser.description else None
    )
    excerpt_text = _collapse_text(" ".join(parser.text_parts), 400)
    site_name = _collapse_text(parser.site_name, 200) if parser.site_name else None
    return title, description, excerpt_text or None, site_name


async def preview_url(
    url: str,
    *,
    settings: LinkPreviewSettings | None = None,
    resolver: Resolver = resolve_public_addresses,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LinkPreviewData:
    """Fetch a public URL through a DNS-pinned, bounded connection."""

    preview_settings = settings or get_link_preview_settings()
    requested_url, _, _ = _normalize_url(url, preview_settings)
    current_url = requested_url

    timeout = httpx.Timeout(preview_settings.timeout_seconds)
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=timeout,
        trust_env=False,
        transport=transport,
    ) as client:
        for redirect_count in range(preview_settings.max_redirects + 1):
            normalized_url, hostname, port = _normalize_url(
                current_url,
                preview_settings,
            )
            addresses = await resolver(hostname, port)
            pinned_url = _pinned_url(normalized_url, addresses[0])
            scheme = urlsplit(normalized_url).scheme
            request = client.build_request(
                "GET",
                pinned_url,
                headers={
                    "Accept": "text/html, application/xhtml+xml, text/plain;q=0.8",
                    "Accept-Encoding": "identity",
                    "Connection": "close",
                    "Host": _host_header(hostname, port, scheme),
                    "User-Agent": USER_AGENT,
                },
                extensions={"sni_hostname": hostname},
            )

            try:
                response = await client.send(request, stream=True)
            except httpx.TimeoutException as exc:
                raise LinkPreviewTimeoutError(
                    "La destination a dépassé le délai prévu."
                ) from exc
            except httpx.HTTPError as exc:
                raise LinkPreviewFetchError(
                    "La destination ne répond pas correctement."
                ) from exc

            try:
                if response.status_code in REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise LinkPreviewFetchError(
                            "La destination a renvoyé une redirection incomplète."
                        )
                    if redirect_count >= preview_settings.max_redirects:
                        raise LinkPreviewFetchError(
                            "La destination a dépassé la limite de redirections."
                        )
                    current_url = urljoin(normalized_url, location)
                    continue

                if response.status_code >= 400:
                    raise LinkPreviewFetchError(
                        f"La destination a renvoyé le statut HTTP {response.status_code}."
                    )

                content_type_header = response.headers.get("content-type", "")
                content_type = content_type_header.split(";", 1)[0].strip().lower()
                if content_type not in ALLOWED_CONTENT_TYPES:
                    raise LinkPreviewContentError(
                        "Ce type de contenu ne peut pas être prévisualisé en texte."
                    )

                chunks: list[bytes] = []
                received = 0
                truncated = False
                async for chunk in response.aiter_bytes():
                    remaining = preview_settings.max_response_bytes - received
                    if len(chunk) > remaining:
                        chunks.append(chunk[:remaining])
                        truncated = True
                        break
                    chunks.append(chunk)
                    received += len(chunk)

                body = b"".join(chunks)
                title, description, excerpt, site_name = _parse_preview(
                    body=body,
                    content_type=content_type,
                    content_type_header=content_type_header,
                    hostname=hostname,
                )
                return LinkPreviewData(
                    requested_url=requested_url,
                    final_url=normalized_url,
                    domain=hostname,
                    title=title,
                    description=description,
                    excerpt=excerpt,
                    site_name=site_name,
                    content_type=content_type,
                    status_code=response.status_code,
                    fetched_at=datetime.now(UTC),
                    truncated=truncated,
                )
            finally:
                await response.aclose()

    raise LinkPreviewFetchError("La destination n’a pas pu être prévisualisée.")
