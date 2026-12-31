from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXMemory
from app.agentx.profile.application.get_profile import GetProfile


class ListMemory:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXMemory]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXMemory)
            .filter(
                AgentXMemory.workspace_id == user["workspace_id"],
                AgentXMemory.user_id == user["id"],
            )
            .order_by(AgentXMemory.created_at.asc(), AgentXMemory.id.asc())
            .all()
        )
