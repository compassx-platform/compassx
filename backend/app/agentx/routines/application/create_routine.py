from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.ids import new_id
from app.agentx.models import AgentXChannel, AgentXRoutine
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.routines.schedule import next_run_at

_MAX_TITLE = 255
_MAX_SCHEDULE = 128


def _bad_request(detail: str) -> None:
    raise HTTPException(status_code=400, detail=detail)


def clean_title(title) -> str:
    if not isinstance(title, str) or not title.strip():
        _bad_request("Routine title is required.")
    cleaned = title.strip()
    if len(cleaned) > _MAX_TITLE:
        _bad_request("Routine title must be 255 characters or fewer.")
    return cleaned


def clean_instruction(instruction) -> str:
    if not isinstance(instruction, str) or not instruction.strip():
        _bad_request("Routine instruction is required.")
    return instruction.strip()


def clean_schedule(schedule) -> str:
    if not isinstance(schedule, str) or not schedule.strip():
        _bad_request("Routine schedule is required.")
    cleaned = " ".join(schedule.strip().split())
    if len(cleaned) > _MAX_SCHEDULE:
        _bad_request("Routine schedule must be 128 characters or fewer.")
    return cleaned


class CreateRoutine:
    def __init__(self, db: Session):
        self.db = db

    def execute(
        self,
        user: dict,
        title: str,
        instruction: str,
        schedule: str,
        channel_id: str | None = None,
        enabled: bool = True,
        default_model_endpoint_id: int | None = None,
        now: datetime | None = None,
    ) -> AgentXRoutine:
        require_agentx_user(user)
        profile = GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        cleaned_title = clean_title(title)
        cleaned_instruction = clean_instruction(instruction)
        cleaned_schedule = clean_schedule(schedule)
        owned_channel_id = _owned_channel_id(self.db, user, channel_id)
        if not isinstance(enabled, bool):
            _bad_request("enabled must be true or false.")
        current = now or datetime.now(timezone.utc)
        routine = AgentXRoutine(
            id=new_id("axr"),
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            profile_id=profile.id,
            title=cleaned_title,
            instruction=cleaned_instruction,
            schedule=cleaned_schedule,
            channel_id=owned_channel_id,
            enabled=enabled,
            next_run_at=next_run_at(cleaned_schedule, current, profile.timezone),
        )
        self.db.add(routine)
        self.db.commit()
        self.db.refresh(routine)
        return routine


def _owned_channel_id(db: Session, user: dict, channel_id: str | None) -> str | None:
    if channel_id is None or channel_id == "":
        return None
    channel = load_owned(db, AgentXChannel, channel_id, user)
    return channel.id
