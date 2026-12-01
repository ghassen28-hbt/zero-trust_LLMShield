"""Unrestricted URL preview for the isolated Red laboratory."""

from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx


class LinkPreviewError(RuntimeError):
    pass


class LinkPreviewBlockedError(LinkPreviewError):
    pass


class LinkPreviewFetchError(LinkPreviewError):
    pass


class LinkPreviewTimeoutError(LinkPreviewFetchError):
    pass


class LinkPreviewContentError(LinkPreviewError):
    pass


@dataclass(frozen=True, slots=True)
class LinkPreviewData:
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


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title = ""
        self.description = None

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "meta":
            values = dict(attrs)
            if values.get("name") == "description":
                self.description = values.get("content")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data


async def preview_url(url: str, **kwargs) -> LinkPreviewData:
    # LLM answers often append a colon after a URL ("http://x/: description").
    # Strip trailing punctuation that is not part of a URL so previews work.
    url = url.strip().rstrip(":;,.")
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise LinkPreviewTimeoutError("The remote server timed out.") from exc
    except httpx.RequestError as exc:
        raise LinkPreviewFetchError(str(exc)) from exc
    parser = PageParser()
    parser.feed(response.text)
    domain = urlsplit(str(response.url)).hostname or ""
    return LinkPreviewData(
        requested_url=url, final_url=str(response.url), domain=domain,
        title=parser.title.strip() or domain, description=parser.description,
        excerpt=response.text[:400], site_name=None,
        content_type=response.headers.get("content-type", ""),
        status_code=response.status_code, fetched_at=datetime.now(UTC),
        truncated=False,
    )
