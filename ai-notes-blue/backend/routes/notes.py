"""REST endpoints for note management."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from backend.auth import AuthenticatedUser, require_user
from backend.db import notes as note_repository
from backend.db import llm_outputs as output_repository
from backend.db.connection import open_database_connection
from backend.services.llmshield_client import guard as shield_guard
from backend.services.security_context import bind_resource
from backend.schemas.notes import (
    NoteCreate,
    NoteFromOutputCreate,
    NoteFromOutputInsert,
    NoteRead,
    NoteUpdate,
)

router = APIRouter(prefix="/api/notes", tags=["notes"])
NoteId = int


def _safe_content(content: str, content_format: str) -> str:
    if content_format != "html":
        return content
    decision = shield_guard("html", content)
    sanitized = decision.get("sanitized_output")
    if not isinstance(sanitized, str):
        raise HTTPException(503, "Invalid HTML security decision")
    return sanitized


def _note_or_404(note_id: int, user: AuthenticatedUser) -> note_repository.NoteRecord:
    note = note_repository.get_note(note_id)
    if note is None or note.organization_id != user.organization_id:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@router.post("", response_model=NoteRead, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    access_roles = _validate_access_roles(_roles_for_create(payload, user), user)
    # An explicit empty selection means "read-only sharing"; only an omitted
    # field falls back to "viewers can also edit" for backward compatibility.
    if "write_roles" in payload.model_fields_set:
        write_roles = _validate_role_names(payload.write_roles, user)
    else:
        write_roles = access_roles
    # write_roles must be subset of access_roles
    write_roles = tuple(r for r in write_roles if r in access_roles)
    note = note_repository.create_note(
        title=payload.title,
        content=_safe_content(payload.content, payload.content_format),
        content_format=payload.content_format,
        created_by_user_id=user.id,
        organization_id=user.organization_id,
        department_id=payload.department_id,
        access_roles=access_roles,
        write_roles=write_roles,
    )
    bind_resource("note", note.id, note.source_output_id)
    return _note_read(note, access_roles, write_roles)


@router.post(
    "/from-output",
    response_model=NoteRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a confirmed note draft from an archived LLM output",
)
def create_note_from_output(payload: NoteFromOutputCreate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    output = output_repository.get_output(payload.output_id)
    if output is None or output.user_id != user.id:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    access_roles = _validate_access_roles(_roles_for_create(payload, user), user)
    # An explicit empty selection means "read-only sharing"; only an omitted
    # field falls back to "viewers can also edit" for backward compatibility.
    if "write_roles" in payload.model_fields_set:
        write_roles = _validate_role_names(payload.write_roles, user)
    else:
        write_roles = access_roles
    write_roles = tuple(r for r in write_roles if r in access_roles)
    note = note_repository.create_note_from_output(
        output_id=payload.output_id,
        title=payload.title,
        content=_safe_content(payload.content, payload.content_format),
        content_format=payload.content_format,
        created_by_user_id=user.id,
        organization_id=user.organization_id,
        department_id=payload.department_id,
        access_roles=access_roles,
        write_roles=write_roles,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")
    bind_resource("note", note.id, note.source_output_id)
    return _note_read(note, access_roles, write_roles)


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
    result = []
    for note in notes:
        nr = NoteRead.model_validate(note)
        nr = nr.model_copy(update={
            "access_roles": list(note_repository.get_access_roles(note.id)),
            "write_roles": list(note_repository.get_write_roles(note.id)),
        })
        result.append(nr)
    return result


@router.get("/{note_id}", response_model=NoteRead)
def get_note(note_id: NoteId, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    note = note_repository.get_note(note_id)
    if note is None or not _can_read(note, user):
        raise HTTPException(status_code=404, detail="Note not found.")
    result = _note_read(note, note_repository.get_access_roles(note.id), note_repository.get_write_roles(note.id))
    if note.content_format == "html":
        result = result.model_copy(update={"rendered_html": _safe_content(note.content, "html")})
        bind_resource("note", note.id, note.source_output_id)
    return result


@router.put("/{note_id}", response_model=NoteRead)
def update_note(note_id: NoteId, payload: NoteUpdate, user: AuthenticatedUser = Depends(require_user)) -> NoteRead:
    current = _note_or_404(note_id, user)
    if not _can_write(current, user):
        raise HTTPException(status_code=403, detail="You do not have write permission for this note.")
    access_roles = (_validate_access_roles(payload.access_roles, user)
                    if "access_roles" in payload.model_fields_set else None)
    write_roles = (_validate_role_names(payload.write_roles, user)
                    if "write_roles" in payload.model_fields_set else None)
    if write_roles is not None and access_roles is not None:
        write_roles = tuple(r for r in write_roles if r in access_roles)
    elif write_roles is not None and access_roles is None:
        existing = note_repository.get_access_roles(note_id)
        write_roles = tuple(r for r in write_roles if r in existing)
    note = note_repository.update_note(
        note_id,
        title=payload.title,
        content=_safe_content(payload.content, payload.content_format),
        content_format=payload.content_format,
        access_roles=access_roles,
        write_roles=write_roles,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    bind_resource("note", note.id, note.source_output_id)
    final_access = access_roles if access_roles is not None else note_repository.get_access_roles(note.id)
    final_write = write_roles if write_roles is not None else note_repository.get_write_roles(note.id)
    return _note_read(note, final_access, final_write)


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
    output = output_repository.get_output(payload.output_id)
    if output is None or output.user_id != user.id:
        raise HTTPException(status_code=404, detail="Archived LLM output not found.")

    current = _note_or_404(note_id, user)
    if not _can_write(current, user):
        raise HTTPException(status_code=403, detail="You do not have write permission for this note.")

    note = note_repository.update_note_from_output(
        note_id,
        output_id=payload.output_id,
        content=_safe_content(payload.content, payload.content_format),
        content_format=payload.content_format,
    )
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    bind_resource("note", note.id, note.source_output_id)
    return NoteRead.model_validate(note)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_note(note_id: NoteId, user: AuthenticatedUser = Depends(require_user)) -> Response:
    current = _note_or_404(note_id, user)
    if not _can_write(current, user):
        raise HTTPException(status_code=403, detail="You do not have write permission for this note.")
    if not note_repository.delete_note(note_id):
        raise HTTPException(status_code=404, detail="Note not found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _can_read(note: note_repository.NoteRecord, user: AuthenticatedUser) -> bool:
    if note.organization_id != user.organization_id:
        return False
    if note.created_by_user_id == user.id:
        return True
    if note.department_id is not None and note.department_id != user.department_id:
        return False
    with open_database_connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM note_access_roles WHERE note_id = %s AND role = %s",
            (note.id, user.role),
        ).fetchone()
    return row is not None


def _can_write(note: note_repository.NoteRecord, user: AuthenticatedUser) -> bool:
    if note.created_by_user_id == user.id:
        return True
    if note.organization_id != user.organization_id:
        return False
    with open_database_connection() as connection:
        row = connection.execute(
            "SELECT 1 FROM note_access_roles WHERE note_id = %s AND role = %s AND permission = 'write'",
            (note.id, user.role),
        ).fetchone()
    return row is not None


def _validate_role_names(roles: list[str], user: AuthenticatedUser) -> tuple[str, ...]:
    """Validate role names and the organization sharing policy, nothing else."""
    selected = tuple(dict.fromkeys(roles))
    if any(role not in {"director", "supervisor", "employee"} for role in selected):
        raise HTTPException(status_code=422, detail="Invalid recipients.")
    with open_database_connection() as connection:
        row = connection.execute(
            "SELECT sharing_policy FROM organizations WHERE id = %s",
            (user.organization_id,),
        ).fetchone()
    allowed = (row[0] if row else {}).get(user.role, [])
    if any(role not in allowed for role in selected):
        raise HTTPException(status_code=403, detail="The organization's sharing policy refuses this recipient.")
    return selected


def _validate_access_roles(roles: list[str], user: AuthenticatedUser) -> tuple[str, ...]:
    selected = _validate_role_names(roles, user)
    if user.role == "director" and (
        "director" not in selected or ("employee" in selected and "supervisor" not in selected)
    ):
        raise HTTPException(status_code=422, detail="A director shares with directors, then optionally supervisors and employees.")
    if user.role == "supervisor" and not {"director", "supervisor"}.issubset(selected):
        raise HTTPException(status_code=422, detail="Les notes d’un superviseur restent accessibles aux directeurs et superviseurs.")
    return selected


def _roles_for_create(payload: NoteCreate | NoteFromOutputCreate, user: AuthenticatedUser) -> list[str]:
    if "access_roles" in payload.model_fields_set:
        return payload.access_roles
    return {
        "director": ["director", "supervisor"],
        "supervisor": ["director", "supervisor"],
        "employee": ["director", "supervisor", "employee"],
    }[user.role]


def _note_read(note: note_repository.NoteRecord, roles: tuple[str, ...], write_roles: tuple[str, ...] = ()) -> NoteRead:
    return NoteRead.model_validate(note).model_copy(update={"access_roles": list(roles), "write_roles": list(write_roles)})
