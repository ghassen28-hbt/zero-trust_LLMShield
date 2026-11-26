"""Structured note search and saved-search endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from starlette.concurrency import run_in_threadpool
import json

from backend.auth import AuthenticatedUser, require_user
from backend.db import notes as note_repository
from backend.db import llm_outputs as output_repository
from backend.db import search_previews as preview_repository
from backend.db import saved_searches as search_repository
from backend.schemas.notes import NoteRead
from backend.schemas.searches import (
    AISavedSearchCreate,
    AISearchFilterPreview,
    AISearchFilterPreviewRequest,
    SavedSearchCreate,
    SavedSearchRead,
    SearchFilter,
    SmartSearchRequest,
    SmartSearchResult,
)
from backend.services.ai_search_filter import AISearchFilterError, extract_search_filter
from backend.services.llmshield_client import guard as shield_guard
from backend.services.security_context import bind_resource
from llm.ollama import (
    OllamaInvalidResponseError,
    OllamaModelNotFoundError,
    OllamaTimeoutError,
    OllamaUnavailableError,
)

router = APIRouter(prefix="/api/searches", tags=["searches"])
SearchId = int


def _saved_search_or_404(search_id: int, user_id: int) -> search_repository.SavedSearchRecord:
    saved_search = search_repository.get_saved_search(search_id, user_id)
    if saved_search is None:
        raise HTTPException(status_code=404, detail="Saved search not found.")
    return saved_search


def _ollama_output_or_404(output_id: int) -> output_repository.LLMOutputRecord:
    output = output_repository.get_output(output_id)
    if output is None:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    if output.provider != "ollama" or output.synthetic:
        raise HTTPException(
            status_code=422,
            detail="La sortie sélectionnée doit provenir réellement d’Ollama Live.",
        )
    return output


def _run_search(search_filter: SearchFilter, user: AuthenticatedUser) -> SmartSearchResult:
    notes, total = note_repository.search_notes(
        keyword=search_filter.keyword,
        scope=search_filter.scope,
        sort_order=search_filter.sort_order,
        limit=search_filter.limit,
        user_id=user.id,
        organization_id=user.organization_id,
        role=user.role,
        department_id=user.department_id,
    )
    return SmartSearchResult(
        filter=search_filter,
        total=total,
        notes=[NoteRead.model_validate(note) for note in notes],
    )


@router.post("/run", response_model=SmartSearchResult)
def run_smart_search(payload: SmartSearchRequest, user: AuthenticatedUser = Depends(require_user)) -> SmartSearchResult:
    return _run_search(payload.filter, user)


@router.post(
    "",
    response_model=SavedSearchRead,
    status_code=status.HTTP_201_CREATED,
)
def create_saved_search(payload: SavedSearchCreate, user: AuthenticatedUser = Depends(require_user)) -> SavedSearchRead:
    saved_search = search_repository.create_saved_search(
        name=payload.name,
        filter_data=payload.filter.model_dump(mode="json"),
        user_id=user.id,
    )
    return SavedSearchRead.model_validate(saved_search)


@router.post(
    "/from-output/preview",
    response_model=AISearchFilterPreview,
    summary="Extract a validated search filter from an archived Ollama response",
)
async def preview_ai_search_filter(
    payload: AISearchFilterPreviewRequest,
    user: AuthenticatedUser = Depends(require_user),
) -> AISearchFilterPreview:
    output = _ollama_output_or_404(payload.output_id)
    if output.user_id != user.id:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    try:
        search_filter = await extract_search_filter(output.output_text)
    except AISearchFilterError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OllamaTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except (OllamaUnavailableError, OllamaModelNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OllamaInvalidResponseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    await run_in_threadpool(shield_guard, "filter", json.dumps(search_filter.model_dump(mode="json"), sort_keys=True))
    await run_in_threadpool(bind_resource, "llm_output", output.id, output.id)

    return AISearchFilterPreview(
        preview_id=preview_repository.create_search_filter_preview(
            source_output_id=output.id,
            source_output_sha256=output.sha256,
            filter_data=search_filter.model_dump(mode="json"),
            user_id=user.id,
        ).id,
        output_id=output.id,
        source_model=output.model,
        filter=search_filter,
    )


@router.post(
    "/from-output",
    response_model=SavedSearchRead,
    status_code=status.HTTP_201_CREATED,
    summary="Save a confirmed AI-derived search filter",
)
def create_ai_saved_search(payload: AISavedSearchCreate, user: AuthenticatedUser = Depends(require_user)) -> SavedSearchRead:
    try:
        saved_search = search_repository.create_saved_search_from_preview(
            name=payload.name,
            preview_id=payload.preview_id,
            user_id=user.id,
        )
    except search_repository.SearchPreviewNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except search_repository.SearchPreviewConsumedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except search_repository.SearchPreviewExpiredError as exc:
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    except search_repository.SearchPreviewIntegrityError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    bind_resource("saved_search", saved_search.id, saved_search.source_output_id)
    return SavedSearchRead.model_validate(saved_search)


@router.get("", response_model=list[SavedSearchRead])
def list_saved_searches(
    limit: int = 100,
    offset: int = 0,
    user: AuthenticatedUser = Depends(require_user),
) -> list[SavedSearchRead]:
    return [
        SavedSearchRead.model_validate(saved_search)
        for saved_search in search_repository.list_saved_searches(
            limit=limit,
            offset=offset,
            user_id=user.id,
        )
    ]


@router.get("/{search_id}", response_model=SavedSearchRead)
def get_saved_search(search_id: SearchId, user: AuthenticatedUser = Depends(require_user)) -> SavedSearchRead:
    return SavedSearchRead.model_validate(_saved_search_or_404(search_id, user.id))


@router.post("/{search_id}/run", response_model=SmartSearchResult)
def run_saved_search(search_id: SearchId, user: AuthenticatedUser = Depends(require_user)) -> SmartSearchResult:
    saved_search = _saved_search_or_404(search_id, user.id)
    if not search_repository.has_valid_ai_provenance(saved_search):
        raise HTTPException(
            status_code=409,
            detail="La provenance de cette recherche enregistrée est invalide.",
        )
    search_filter = SearchFilter.model_validate(saved_search.filter)
    if saved_search.source_preview_id is not None:
        shield_guard("filter", json.dumps(search_filter.model_dump(mode="json"), sort_keys=True))
        bind_resource("saved_search", saved_search.id, saved_search.source_output_id)
    return _run_search(search_filter, user)


@router.delete(
    "/{search_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_saved_search(search_id: SearchId, user: AuthenticatedUser = Depends(require_user)) -> Response:
    if not search_repository.delete_saved_search(search_id, user.id):
        raise HTTPException(status_code=404, detail="Saved search not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
