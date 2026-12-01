"""Guarded Link Preview endpoint."""

from fastapi import APIRouter, Depends, HTTPException
from backend.auth import AuthenticatedUser, require_user

from backend.config import LinkPreviewConfigurationError
from backend.schemas.links import LinkPreviewRead, LinkPreviewRequest
from backend.services.link_preview import (
    LinkPreviewBlockedError,
    LinkPreviewContentError,
    LinkPreviewFetchError,
    LinkPreviewTimeoutError,
)
from backend.services import llmshield_client
from datetime import UTC, datetime
from urllib.parse import urlsplit
from backend.services.link_preview import _parse_preview

router = APIRouter(prefix="/api/links", tags=["links"])


@router.post(
    "/preview",
    response_model=LinkPreviewRead,
    summary="Preview a public URL as inert text",
)
async def create_link_preview(payload: LinkPreviewRequest, user: AuthenticatedUser = Depends(require_user)) -> LinkPreviewRead:
    # LLM answers often append a colon after a URL ("http://x/: description").
    # Strip trailing punctuation before the guard so a demo URL still resolves.
    requested_url = payload.url.strip().rstrip(":;,.")
    try:
        fetched = await llmshield_client.fetch(requested_url)
        final_url = fetched["final_url"]
        domain = urlsplit(final_url).hostname or ""
        body = fetched["body"].encode("utf-8")
        title, description, excerpt, site_name = _parse_preview(
            body=body, content_type=fetched["content_type"],
            content_type_header=fetched["content_type"], hostname=domain)
        preview = LinkPreviewRead(requested_url=requested_url, final_url=final_url,
                                  domain=domain, title=title, description=description,
                                  excerpt=excerpt, site_name=site_name,
                                  content_type=fetched["content_type"],
                                  status_code=fetched["status_code"],
                                  fetched_at=datetime.now(UTC), truncated=False)
    except LinkPreviewBlockedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LinkPreviewTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except LinkPreviewContentError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except LinkPreviewFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except LinkPreviewConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="Link Preview is unavailable in the local configuration.",
        ) from exc

    return LinkPreviewRead.model_validate(preview)
