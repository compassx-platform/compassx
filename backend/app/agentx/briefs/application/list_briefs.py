from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXBrief
from app.agentx.profile.application.get_profile import GetProfile


class ListBriefs:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXBrief]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXBrief)
            .filter(
                AgentXBrief.workspace_id == user["workspace_id"],
                AgentXBrief.user_id == user["id"],
            )
            .order_by(AgentXBrief.created_at.desc(), AgentXBrief.id.desc())
            .all()
        )
