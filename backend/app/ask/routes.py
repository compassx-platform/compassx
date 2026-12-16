"""Ask HTTP routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ask.service import get_conversation, list_conversations, send_message
from app.database import get_account_db, get_system_db
from app.governance.dependencies import Guard, get_guard

router = APIRouter(prefix="/api/v1/ask", tags=["ask"])


class AskMessageBody(BaseModel):
    content: str = ""
    conversation_id: int | None = None
    choice_id: str | None = None


@router.get("/conversations")
def list_ask_conversations(
    db: Session = Depends(get_system_db),
    guard: Guard = Depends(get_guard),
):
    return list_conversations(db, guard, guard.principal.id)


@router.get("/conversations/{conversation_id}")
def read_ask_conversation(
    conversation_id: int,
    db: Session = Depends(get_system_db),
    guard: Guard = Depends(get_guard),
):
    return get_conversation(db, guard, guard.principal.id, conversation_id)


@router.post("/messages")
async def post_ask_message(
    body: AskMessageBody,
    system_db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    return await send_message(
        system_db=system_db,
        account_db=account_db,
        guard=guard,
        user_id=guard.principal.id,
        content=body.content,
        conversation_id=body.conversation_id,
        choice_id=body.choice_id,
    )
