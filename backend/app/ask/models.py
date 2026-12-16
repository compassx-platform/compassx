"""Ask conversations live beside agent chats, in the system database."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

from app.database import SystemBase as Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AskConversation(Base):
    __tablename__ = "ask_conversations"
    __table_args__ = (
        Index("idx_ask_conversations_owner", "workspace_id", "user_id"),
        {"schema": "ai"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    title = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class AskMessage(Base):
    __tablename__ = "ask_messages"
    __table_args__ = (
        Index("idx_ask_messages_conversation", "conversation_id"),
        {"schema": "ai"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("ai.ask_conversations.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=True)
    kind = Column(String(16), nullable=True)
    agent_id = Column(String(32), nullable=True)
    agent_name = Column(Text, nullable=True)
    child_session_id = Column(Integer, nullable=True)
    sql = Column(Text, nullable=True)
    result = Column(JSONB, nullable=True)
    trace = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AskAgentSession(Base):
    __tablename__ = "ask_agent_sessions"
    __table_args__ = (
        UniqueConstraint("conversation_id", "agent_id", name="uq_ask_agent_session"),
        {"schema": "ai"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("ai.ask_conversations.id", ondelete="CASCADE"), nullable=False)
    agent_id = Column(Integer, ForeignKey("ai.agents.id", ondelete="CASCADE"), nullable=False)
    chat_session_id = Column(Integer, ForeignKey("ai.chat_sessions.id", ondelete="CASCADE"), nullable=False)
