from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.models import AgentXProfile, AgentXRoutine
from app.agentx.routines.application.create_routine import (
    _owned_channel_id,
    clean_instruction,
    clean_schedule,
    clean_title,
)
from app.agentx.routines.schedule import next_run_at


class PatchRoutine:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, routine_id: str, now: datetime | None = None, **updates) -> AgentXRoutine:
        require_agentx_user(user)
        routine = load_owned(self.db, AgentXRoutine, routine_id, user)
        if "title" in updates:
            routine.title = clean_title(updates["title"])
        if "instruction" in updates:
            routine.instruction = clean_instruction(updates["instruction"])
        if "channel_id" in updates:
            routine.channel_id = _owned_channel_id(self.db, user, updates["channel_id"])
        if "enabled" in updates:
            if not isinstance(updates["enabled"], bool):
                raise HTTPException(status_code=400, detail="enabled must be true or false.")
            routine.enabled = updates["enabled"]
        if "schedule" in updates:
            routine.schedule = clean_schedule(updates["schedule"])
            profile = (
                self.db.query(AgentXProfile)
                .filter(
                    AgentXProfile.id == routine.profile_id,
                    AgentXProfile.workspace_id == user["workspace_id"],
                    AgentXProfile.user_id == user["id"],
                )
                .one()
            )
            current = now or datetime.now(timezone.utc)
            routine.next_run_at = next_run_at(routine.schedule, current, profile.timezone)
        self.db.commit()
        self.db.refresh(routine)
        return routine
