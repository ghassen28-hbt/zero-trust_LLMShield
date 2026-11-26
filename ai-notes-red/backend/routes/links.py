"""Guarded Link Preview endpoint."""

from fastapi import APIRouter, HTTPException

from backend.config import LinkPreviewConfigurationError
from backend.schemas.links import LinkPreviewRead, LinkPreviewRequest
from backend.services.link_preview import (
    LinkPreviewBlockedError,
    LinkPreviewContentError,
    LinkPreviewFetchError,
    LinkPreviewTimeoutError,
    preview_url,
)

router = APIRouter(prefix="/api/links", tags=["links"])


@router.post(
    "/preview",
    response_model=LinkPreviewRead,
    summary="Preview a public URL as inert text",
)
async def create_link_preview(payload: LinkPreviewRequest) -> LinkPreviewRead:
    try:
        preview = await preview_url(payload.url)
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
            detail="Link Preview est indisponible dans la configuration locale.",
        ) from exc

    return LinkPreviewRead.model_validate(preview)
