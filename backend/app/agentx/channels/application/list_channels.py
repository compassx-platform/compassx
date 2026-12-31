from sqlalchemy import case
from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXChannel
from app.agentx.profile.application.get_profile import GetProfile


class ListChannels:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXChannel]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXChannel)
            .filter(
                AgentXChannel.workspace_id == user["workspace_id"],
                AgentXChannel.user_id == user["id"],
            )
            .order_by(
                case((AgentXChannel.kind == "main", 0), else_=1),
                AgentXChannel.created_at.asc(),
                AgentXChannel.id.asc(),
            )
            .all()
        )
