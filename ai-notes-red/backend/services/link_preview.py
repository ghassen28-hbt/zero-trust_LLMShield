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
