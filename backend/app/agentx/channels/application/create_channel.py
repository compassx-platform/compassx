from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXChannel
from app.agentx.profile.application.get_profile import GetProfile

_MAX_CHANNEL_NAME = 255


def _clean_channel_name(name: str) -> str:
    if not isinstance(name, str):
        raise HTTPException(status_code=400, detail="Channel name is required.")
    cleaned = name.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Channel name is required.")
    if len(cleaned) > _MAX_CHANNEL_NAME:
        raise HTTPException(status_code=400, detail="Channel name must be 255 characters or fewer.")
    return cleaned


class CreateChannel:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, name: str, default_model_endpoint_id: int | None = None) -> AgentXChannel:
        require_agentx_user(user)
        cleaned = _clean_channel_name(name)
        profile = GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        channel = AgentXChannel(
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            profile_id=profile.id,
            kind="topic",
            name=cleaned,
        )
        self.db.add(channel)
        self.db.commit()
        self.db.refresh(channel)
        return channel
