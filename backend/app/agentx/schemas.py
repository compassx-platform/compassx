from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProfileOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    model_endpoint_id: int | None = None
    brief_time: str
    timezone: str | None = None
    check_in_interval_minutes: int
    paused: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProfilePatch(BaseModel):
    model_endpoint_id: int | None = None
    brief_time: str | None = Field(default=None, max_length=8)
    timezone: str | None = Field(default=None, max_length=64)
    check_in_interval_minutes: int | None = Field(default=None, ge=1)
    paused: bool | None = None


class ModelOut(BaseModel):
    id: int
    name: str
    is_default: bool


class ChannelOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    profile_id: str
    kind: str
    name: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChannelCreate(BaseModel):
    name: str = ""


class MessageOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    channel_id: str
    role: str
    content: str
    task_id: str | None = None
    approval_id: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    content: str = ""


class TaskOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    profile_id: str
    channel_id: str
    title: str
    status: str
    steps: list[Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TaskCreate(BaseModel):
    title: str = ""
    channel_id: str | None = None
    status: str = "active"
    steps: list[Any] | None = None


class TaskPatch(BaseModel):
    title: str | None = None
    status: str | None = None
    steps: list[Any] | None = None


class ApprovalOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    task_id: str
    action: str
    target: str
    summary: str
    status: str
    created_at: datetime
    resolved_at: datetime | None = None

    model_config = {"from_attributes": True}


class BriefOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    profile_id: str
    kind: str
    status: str
    body: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RoutineOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    profile_id: str
    title: str
    instruction: str
    schedule: str
    channel_id: str | None = None
    enabled: bool
    next_run_at: datetime | None = None
    last_run_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RoutineCreate(BaseModel):
    title: str = ""
    instruction: str = ""
    schedule: str = ""
    channel_id: str | None = None
    enabled: bool = True


class RoutinePatch(BaseModel):
    title: str | None = None
    instruction: str | None = None
    schedule: str | None = None
    channel_id: str | None = None
    enabled: bool | None = None


class MemoryOut(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    profile_id: str
    note: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}

