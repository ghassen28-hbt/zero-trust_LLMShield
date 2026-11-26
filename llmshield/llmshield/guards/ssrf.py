"""Pinned, bounded HTTP fetch for public destinations."""

from __future__ import annotations

import ipaddress
import asyncio
import socket
from concurrent.futures import ThreadPoolExecutor, TimeoutError as DNSTimeout
from threading import BoundedSemaphore
from dataclasses import dataclass
from time import perf_counter
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

from llmshield.models import Decision, Status, make_decision
from llmshield.policy import Policy


@dataclass(frozen=True)
class FetchResult:
    decision: Decision
    final_url: str | None = None
    status_code: int | None = None
    content_type: str | None = None
    body: str | None = None


class DestinationDenied(ValueError):
    pass


_dns_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="shield-dns")
_dns_slots = BoundedSemaphore(8)


def _address(host: str, port: int, policy: Policy) -> str:
    if not _dns_slots.acquire(blocking=False):
        raise DestinationDenied("Destination unavailable")
    try:
        pending = _dns_pool.submit(socket.getaddrinfo, host, port, 0, socket.SOCK_STREAM)
    except RuntimeError:
        _dns_slots.release()
        raise DestinationDenied("Destination unavailable") from None
    pending.add_done_callback(lambda _: _dns_slots.release())
    try:
        rows = pending.result(timeout=policy.timeout_seconds)
    except (OSError, DNSTimeout) as exc:
        raise DestinationDenied("Destination unavailable") from exc
    addresses = {row[4][0] for row in rows}
    def public(address: str) -> bool:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
            return False
        if isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or ip.sixtofour or ip.teredo):
            return False
        return True

    if not addresses or (host not in policy.url_allow_hosts and any(not public(ip) for ip in addresses)):
        raise DestinationDenied("Destination denied")
    return sorted(addresses, key=lambda ip: (ipaddress.ip_address(ip).version, ip))[0]


def _validate(url: str, policy: Policy) -> tuple[str, str, int, str]:
    if len(url) > 2048 or any(ord(char) < 32 for char in url):
        raise DestinationDenied("Invalid URL")
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise DestinationDenied("Invalid URL") from exc
    if parsed.scheme.lower() not in {"http", "https"} or parsed.scheme.lower() not in policy.url_schemes or not host or parsed.username is not None or parsed.password is not None or parsed.fragment or "\\" in url:
        raise DestinationDenied("Destination denied")
    host = host.rstrip(".").encode("idna").decode("ascii").lower()
    if not host or "%" in host or any(char.isspace() for char in host):
        raise DestinationDenied("Invalid URL")
    effective_port = port if port is not None else (443 if parsed.scheme.lower() == "https" else 80)
    if effective_port not in policy.url_ports:
        raise DestinationDenied("Destination denied")
    address = _address(host, effective_port, policy)
    normalized = urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path or "/", parsed.query, ""))
    return normalized, host, effective_port, address


def guard_url(url: str, policy: Policy) -> Decision:
    started = perf_counter()
    try:
        _validate(url, policy)
    except (ValueError, UnicodeError):
        return make_decision("ssrf", Status.DENY, "Destination denied", "ssrf.destination", url, started)
    return make_decision("ssrf", Status.ALLOW, "Destination accepted for this check only", "ssrf.destination", url, started)


async def _fetch(url: str, policy: Policy) -> FetchResult:
    started = perf_counter()
    current = url
    timeout = httpx.Timeout(policy.timeout_seconds)
    # A redirect can change hostname while retaining the same pinned IP. Reconnect
    # so TLS validates that hostname instead of reusing the previous TLS session.
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False,
                                 limits=httpx.Limits(max_keepalive_connections=0)) as client:
        for hop in range(policy.max_redirects + 1):
            try:
                normalized, host, port, address = await asyncio.to_thread(_validate, current, policy)
            except (DestinationDenied, UnicodeError):
                return FetchResult(make_decision("ssrf", Status.DENY, "Destination denied", "ssrf.destination", url, started))
            ip_host = f"[{address}]" if ":" in address else address
            parts = urlsplit(normalized)
            pinned = urlunsplit((parts.scheme, f"{ip_host}:{port}", parts.path, parts.query, ""))
            authority = f"[{host}]" if ":" in host else host
            if port != (443 if parts.scheme == "https" else 80):
                authority = f"{authority}:{port}"
            request = client.build_request("GET", pinned, headers={"Host": authority, "Accept-Encoding": "identity"},
                                           extensions={"sni_hostname": host})
            try:
                response = await client.send(request, stream=True)
                try:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location or hop == policy.max_redirects:
                            raise DestinationDenied("Redirect denied")
                        current = urljoin(normalized, location)
                        continue
                    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower().strip()
                    if response.status_code >= 400 or content_type not in policy.fetch_content_types:
                        raise DestinationDenied("Response denied")
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise DestinationDenied("Encoded response denied")
                    chunks: list[bytes] = []
                    size = 0
                    async for chunk in response.aiter_raw():
                        size += len(chunk)
                        if size > policy.max_fetch_bytes:
                            raise DestinationDenied("Response size denied")
                        chunks.append(chunk)
                    body = b"".join(chunks).decode("utf-8", errors="replace")
                    decision = make_decision("ssrf", Status.ALLOW, "Safe fetch completed", "ssrf.safe_fetch", url, started,
                                             metadata={"status_code": response.status_code, "bytes": size, "redirects": hop})
                    return FetchResult(decision, normalized, response.status_code, content_type, body)
                finally:
                    await response.aclose()
            except (httpx.HTTPError, DestinationDenied):
                return FetchResult(make_decision("ssrf", Status.DENY, "Fetch denied or unavailable", "ssrf.safe_fetch", url, started))
    return FetchResult(make_decision("ssrf", Status.DENY, "Fetch denied", "ssrf.safe_fetch", url, started))


async def safe_fetch(url: str, policy: Policy) -> FetchResult:
    """Bound the entire fetch, including DNS, redirects and streamed reads."""
    started = perf_counter()
    try:
        async with asyncio.timeout(policy.timeout_seconds):
            return await _fetch(url, policy)
    except (TimeoutError, ValueError, UnicodeError):
        return FetchResult(make_decision("ssrf", Status.DENY, "Fetch denied or unavailable",
                                         "ssrf.deadline", url, started))
