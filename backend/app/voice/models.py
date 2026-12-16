"""Durable voice turns. One row per utterance, steps in order."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text

from app.database import SystemBase


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class VoiceTurn(SystemBase):
    __tablename__ = "voice_turns"
    __table_args__ = (
        Index("idx_voice_turns_owner", "workspace_id", "user_id", "created_at"),
        {"schema": "ai"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    utterance = Column(Text, nullable=False)
    route = Column(String(300), nullable=False, default="")
    asset = Column(Text, nullable=False, default="")
    model = Column(String(200), nullable=False, default="")
    model_host = Column(String(255), nullable=False, default="")
    model_status = Column(String(32), nullable=False, default="skipped")
    outcome = Column(String(32), nullable=False, default="started")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class VoiceTraceStep(SystemBase):
    __tablename__ = "voice_trace_steps"
    __table_args__ = (
        Index("idx_voice_trace_steps_turn", "turn_id", "seq"),
        {"schema": "ai"},
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    turn_id = Column(Integer, ForeignKey("ai.voice_turns.id", ondelete="CASCADE"), nullable=False)
    seq = Column(Integer, nullable=False)
    step = Column(String(32), nullable=False)
    status = Column(String(32), nullable=False)
    detail = Column(Text, nullable=False, default="")
    model = Column(String(200), nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
