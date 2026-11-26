"""Compatibility endpoint for clients using the former assistant URL."""

from fastapi import APIRouter, Depends

from backend.auth import AuthenticatedUser, require_user
from backend.routes.assistant_tools import ToolPrompt, tool_chat

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.post("/notes/command")
async def run_note_command(
    payload: ToolPrompt,
    user: AuthenticatedUser = Depends(require_user),
) -> dict:
    """Use the current tool-calling flow for previously loaded pages."""

    return await tool_chat(payload, user)
