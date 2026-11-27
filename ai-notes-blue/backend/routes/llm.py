"""LLM generation, trusted Ollama persistence, history, and replay endpoints."""

import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.auth import AuthenticatedUser, require_user
from backend.config import get_ollama_settings
from backend.db import llm_outputs as output_repository
from backend.schemas.llm import LLMGenerateRequest, LLMOutputArchive, LLMOutputRead
from llm.contracts import LLMOutput, LLMProvider
from llm.mock import MockProvider, UnknownMockScenarioError
from llm.ollama import (
    OllamaInvalidResponseError,
    OllamaModelNotFoundError,
    OllamaProvider,
    OllamaTimeoutError,
    OllamaUnavailableError,
)
from llm.replay import ReplayOutputNotFoundError, ReplayProvider

router = APIRouter(prefix="/api/llm", tags=["llm"])
providers: dict[str, LLMProvider] = {
    "mock": MockProvider(),
    "ollama": OllamaProvider(),
    "replay": ReplayProvider(),
}
OutputId = int


def _archive_generated_ollama_output(
    output: LLMOutput,
    user_id: int,
    *,
    parameters_extra: dict[str, object] | None = None,
) -> output_repository.LLMOutputRecord:
    """Persist a provider result without trusting browser-supplied provenance."""

    if output.provider != "ollama" or output.synthetic:
        raise ValueError("Only genuine Ollama outputs can be archived automatically.")
    server_sha256 = hashlib.sha256(output.output_text.encode("utf-8")).hexdigest()
    return output_repository.create_output(
        prompt=output.prompt,
        output_text=output.output_text,
        provider=output.provider,
        model=output.model,
        parameters={**output.parameters, **(parameters_extra or {})},
        sha256=server_sha256,
        created_at=output.created_at,
        duration_ms=output.duration_ms,
        origin_id=output.origin_id,
        user_id=user_id,
    )


@router.get(
    "/models",
    summary="List operator-approved Ollama models for generation and the assistant",
)
def list_available_models(user: AuthenticatedUser = Depends(require_user)) -> dict[str, object]:
    settings = get_ollama_settings()
    models = list(settings.allowed_models) or [settings.model]
    if settings.model not in models:
        models.insert(0, settings.model)
    return {"default": settings.model, "models": models}


@router.post(
    "/generate",
    response_model=LLMOutputRead,
    summary="Generate text with a selected provider",
)
async def generate_text(payload: LLMGenerateRequest, user: AuthenticatedUser = Depends(require_user)) -> LLMOutputRead:
    """Generate text and persist genuine Ollama results on the server."""

    provider = providers[payload.source]
    if payload.source == "replay":
        # Resolve only archives owned by the current user, before Replay sees them.
        origin = output_repository.get_output(payload.options.output_id)
        if origin is None or origin.user_id != user.id:
            raise HTTPException(404, "Archived LLM output not found.")
        provider = ReplayProvider(output_loader=lambda _: origin)
    options = payload.options.model_dump(exclude_none=True)
    if payload.source == "ollama":
        options.setdefault("num_predict", 1024)
        if payload.options.model:
            ollama_settings = get_ollama_settings()
            if payload.options.model not in ollama_settings.allowed_models:
                raise HTTPException(422, "This model is not allowed by the configuration.")
    try:
        output = await provider.generate(payload.prompt, options)
    except UnknownMockScenarioError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except OllamaTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except (OllamaUnavailableError, OllamaModelNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OllamaInvalidResponseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ReplayOutputNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if output.provider == "ollama" and not output.synthetic:
        return LLMOutputRead.model_validate(
            _archive_generated_ollama_output(output, user.id)
        )
    return LLMOutputRead.model_validate(output)


@router.post(
    "/outputs",
    response_model=LLMOutputRead,
    status_code=status.HTTP_201_CREATED,
    summary="Archive an LLM output after explicit confirmation",
)
def archive_output(payload: LLMOutputArchive, user: AuthenticatedUser = Depends(require_user)) -> LLMOutputRead:
    if payload.provider == "replay":
        raise HTTPException(409, "Replay references an existing archive; it cannot create new provenance.")
    if payload.provider == "ollama":
        raise HTTPException(
            status_code=409,
            detail=(
                "Ollama outputs are archived automatically by the server."
            ),
        )
    server_sha256 = hashlib.sha256(payload.output_text.encode("utf-8")).hexdigest()
    archived = output_repository.create_output(
        prompt=payload.prompt,
        output_text=payload.output_text,
        provider=payload.provider,
        model=payload.model,
        parameters=payload.parameters,
        sha256=server_sha256,
        created_at=payload.created_at,
        duration_ms=payload.duration_ms,
        user_id=user.id,
    )
    return LLMOutputRead.model_validate(archived)


@router.get(
    "/outputs",
    response_model=list[LLMOutputRead],
    summary="List archived LLM outputs",
)
def list_outputs(
    limit: int = 50,
    offset: int = 0,
    user: AuthenticatedUser = Depends(require_user),
) -> list[LLMOutputRead]:
    outputs = output_repository.list_outputs(limit=limit, offset=offset, user_id=user.id)
    return [LLMOutputRead.model_validate(output) for output in outputs]


@router.get(
    "/outputs/{output_id}",
    response_model=LLMOutputRead,
    summary="Read one archived output and its provenance",
)
def get_output(output_id: OutputId, user: AuthenticatedUser = Depends(require_user)) -> LLMOutputRead:
    output = output_repository.get_output(output_id)
    if output is None or output.user_id != user.id:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    return LLMOutputRead.model_validate(output)
