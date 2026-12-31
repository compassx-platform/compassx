"""AgentX system-database tables. One private assistant per user per workspace."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.agentx.ids import new_id
from app.database import SystemBase


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AgentXProfile(SystemBase):
    __tablename__ = "agentx_profiles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_agentx_profile_user"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axp"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    model_endpoint_id = Column(Integer, nullable=True)
    brief_time = Column(String(8), nullable=False, default="08:00")
    timezone = Column(String(64), nullable=True)
    check_in_interval_minutes = Column(Integer, nullable=False, default=180)
    paused = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class AgentXChannel(SystemBase):
    __tablename__ = "agentx_channels"
    __table_args__ = (
        Index("idx_agentx_channels_profile", "profile_id"),
        Index(
            "uq_agentx_main_channel",
            "profile_id",
            unique=True,
            sqlite_where=text("kind = 'main'"),
            postgresql_where=text("kind = 'main'"),
        ),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axc"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    profile_id = Column(String(32), ForeignKey("agentx.agentx_profiles.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(16), nullable=False)
    name = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class AgentXMessage(SystemBase):
    __tablename__ = "agentx_messages"
    __table_args__ = (
        Index("idx_agentx_messages_channel", "channel_id", "created_at"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axm"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    channel_id = Column(String(32), ForeignKey("agentx.agentx_channels.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    task_id = Column(String(32), nullable=True)
    approval_id = Column(String(32), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AgentXTask(SystemBase):
    __tablename__ = "agentx_tasks"
    __table_args__ = (
        Index("idx_agentx_tasks_owner", "workspace_id", "user_id"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axt"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    profile_id = Column(String(32), ForeignKey("agentx.agentx_profiles.id", ondelete="CASCADE"), nullable=False)
    channel_id = Column(String(32), ForeignKey("agentx.agentx_channels.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(255), nullable=False)
    status = Column(String(16), nullable=False, default="active")
    steps = Column(JSON().with_variant(JSONB, "postgresql"), nullable=False, default=list)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class AgentXApproval(SystemBase):
    __tablename__ = "agentx_approvals"
    __table_args__ = (
        Index("idx_agentx_approvals_task", "task_id"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axa"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    task_id = Column(String(32), ForeignKey("agentx.agentx_tasks.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(64), nullable=False)
    target = Column(Text, nullable=False, default="")
    summary = Column(Text, nullable=False, default="")
    status = Column(String(16), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    resolved_at = Column(DateTime(timezone=True), nullable=True)


class AgentXBrief(SystemBase):
    __tablename__ = "agentx_briefs"
    __table_args__ = (
        Index("idx_agentx_briefs_profile", "profile_id", "created_at"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axb"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    profile_id = Column(String(32), ForeignKey("agentx.agentx_profiles.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False)
    body = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class AgentXRoutine(SystemBase):
    __tablename__ = "agentx_routines"
    __table_args__ = (
        Index("idx_agentx_routines_profile", "profile_id"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axr"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    profile_id = Column(String(32), ForeignKey("agentx.agentx_profiles.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(255), nullable=False)
    instruction = Column(Text, nullable=False)
    schedule = Column(String(128), nullable=False)
    channel_id = Column(String(32), ForeignKey("agentx.agentx_channels.id", ondelete="SET NULL"), nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    next_run_at = Column(DateTime(timezone=True), nullable=True)
    last_run_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)


class AgentXMemory(SystemBase):
    __tablename__ = "agentx_memory"
    __table_args__ = (
        Index("idx_agentx_memory_profile", "profile_id"),
        {"schema": "agentx"},
    )

    id = Column(String(32), primary_key=True, default=lambda: new_id("axn"))
    workspace_id = Column(String(36), nullable=False)
    user_id = Column(String(255), nullable=False)
    profile_id = Column(String(32), ForeignKey("agentx.agentx_profiles.id", ondelete="CASCADE"), nullable=False)
    note = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)
