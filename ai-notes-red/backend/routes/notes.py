"""REST endpoints for note management."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from backend.auth import AuthenticatedUser, require_user
from backend.db import notes as note_repository
from backend.db import llm_outputs as output_repository
from backend.db.connection import open_database_connection
from backend.schemas.notes import (
    NoteCreate,
    NoteFromOutputCreate,
    NoteFromOutputInsert,
    NoteRead,
    NoteUpdate,
)

router = APIRouter(prefix="/api/notes", tags=["notes"])
NoteId = int


def _note_or_404(note_id: int) -> note_repository.NoteRecord:
    note = note_repository.get_note(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.post("", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    access_roles = _validate_access_roles(_roles_for_create(payload, user), user)
    note = note_repository.create_note(
        title=payload.title,
        content=payload.content,
        content_format=payload.content_format,
        created_by_user_id=user.id,
        organization_id=user.organization_id,
        department_id=payload.department_id,
        access_roles=access_roles,
    )
    return _note_read(note, access_roles)


@router.post(
    "/from-output",
    response_model=NoteRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a confirmed note draft from an archived LLM output",
)
def create_note_from_output(payload: NoteFromOutputCreate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    access_roles = _validate_access_roles(_roles_for_create(payload, user), user)
    note = note_repository.create_note_from_output(
        output_id=payload.output_id,
        title=payload.title,
        content=payload.content,
        content_format=payload.content_format,
        created_by_user_id=user.id,
        organization_id=user.organization_id,
        department_id=payload.department_id,
        access_roles=access_roles,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    return _note_read(note, access_roles)


@router.get("", response_model=list[NoteRead])
def list_notes(
    q: str | None = None,
    search_content: bool = True,
    limit: int = 100,
    offset: int = 0,
    user: AuthenticatedUser = Depends(require_user),
) -> list[NoteRead]:
    query = q.strip() if q and q.strip() else None
    notes = note_repository.list_notes(
        query=query,
        search_content=search_content,
        limit=limit,
        offset=offset,
        user_id=user.id,
        organization_id=user.organization_id,
        role=user.role,
        department_id=user.department_id,
    )
    return [NoteRead.model_validate(note) for note in notes]


@router.get("/{note_id}", response_model=NoteRead)
def get_note(note_id: NoteId, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    note = note_repository.get_note(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return _note_read(note, note_repository.get_access_roles(note.id))


@router.put("/{note_id}", response_model=NoteRead)
def update_note(note_id: NoteId, payload: NoteUpdate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    _note_or_404(note_id)
    access_roles = (_validate_access_roles(payload.access_roles, user)
                    if "access_roles" in payload.model_fields_set else None)
    note = note_repository.update_note(
        note_id,
        title=payload.title,
        content=payload.content,
        content_format=payload.content_format,
        access_roles=access_roles,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return _note_read(note, access_roles if access_roles is not None
                      else note_repository.get_access_roles(note.id))


@router.post(
    "/{note_id}/from-output",
    response_model=NoteRead,
    summary="Insert a confirmed LLM draft into an existing note",
)
def insert_output_into_note(
    note_id: NoteId,
    payload: NoteFromOutputInsert,
    user: AuthenticatedUser = Depends(require_user),
) -> NoteRead:
    if output_repository.get_output(payload.output_id) is None:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")

    _note_or_404(note_id)

    note = note_repository.update_note_from_output(
        note_id,
        output_id=payload.output_id,
        content=payload.content,
        content_format=payload.content_format,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return NoteRead.model_validate(note)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_note(note_id: NoteId, user: AuthenticatedUser = Depends(require_user)) -> Response:
    _note_or_404(note_id)
    if not note_repository.delete_note(note_id):
        raise HTTPException(status_code=404, detail="Note not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _can_read(note: note_repository.NoteRecord, user: AuthenticatedUser) -> bool:
    return True


def _validate_access_roles(roles: list[str], user: AuthenticatedUser) -> tuple[str, ...]:
    return tuple(dict.fromkeys(roles))


def _roles_for_create(payload: NoteCreate | NoteFromOutputCreate, user: AuthenticatedUser) -> list[str]:
    if "access_roles" in payload.model_fields_set:
        return payload.access_roles
    return {
        "director": ["director", "supervisor"],
        "supervisor": ["director", "supervisor"],
        "employee": ["director", "supervisor", "employee"],
    }[user.role]


def _note_read(note: note_repository.NoteRecord, roles: tuple[str, ...]) -> NoteRead:
    return NoteRead.model_validate(note).model_copy(update={"access_roles": list(roles)})
