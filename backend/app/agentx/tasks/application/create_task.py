from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.ids import new_id
from app.agentx.models import AgentXChannel, AgentXTask
from app.agentx.profile.application.get_profile import GetProfile

_MAX_TITLE = 255
_STATUSES = frozenset({"active", "waiting", "saved", "done", "failed"})


def _clean_title(title) -> str:
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=400, detail="Task title is required.")
    cleaned = title.strip()
    if len(cleaned) > _MAX_TITLE:
        raise HTTPException(status_code=400, detail="Task title must be 255 characters or fewer.")
    return cleaned


class CreateTask:
    def __init__(self, db: Session):
        self.db = db

    def execute(
        self,
        user: dict,
        title: str,
        channel_id: str | None = None,
        status: str = "active",
        steps: list | None = None,
        default_model_endpoint_id: int | None = None,
    ) -> AgentXTask:
        require_agentx_user(user)
        profile = GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        cleaned_title = _clean_title(title)
        if status not in _STATUSES:
            raise HTTPException(status_code=400, detail="Task status is invalid.")
        if steps is None:
            steps = []
        if not isinstance(steps, list):
            raise HTTPException(status_code=400, detail="Task steps must be a list.")
        owned_channel_id = _channel_id(self.db, user, profile.id, channel_id)
        task = AgentXTask(
            id=new_id("axt"),
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            profile_id=profile.id,
            channel_id=owned_channel_id,
            title=cleaned_title,
            status=status,
            steps=steps,
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task


def _channel_id(db: Session, user: dict, profile_id: str, channel_id: str | None) -> str:
    if channel_id:
        channel = load_owned(db, AgentXChannel, channel_id, user)
        return channel.id
    channel = (
        db.query(AgentXChannel)
        .filter(
            AgentXChannel.profile_id == profile_id,
            AgentXChannel.kind == "main",
            AgentXChannel.workspace_id == user["workspace_id"],
            AgentXChannel.user_id == user["id"],
        )
        .one()
    )
    return channel.id
