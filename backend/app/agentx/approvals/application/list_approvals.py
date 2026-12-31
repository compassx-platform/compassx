from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXApproval
from app.agentx.profile.application.get_profile import GetProfile


class ListApprovals:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXApproval]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXApproval)
            .filter(
                AgentXApproval.workspace_id == user["workspace_id"],
                AgentXApproval.user_id == user["id"],
            )
            .order_by(AgentXApproval.created_at.desc(), AgentXApproval.id.desc())
            .all()
        )
