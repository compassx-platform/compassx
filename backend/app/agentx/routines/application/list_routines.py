from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXRoutine
from app.agentx.profile.application.get_profile import GetProfile


class ListRoutines:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXRoutine]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXRoutine)
            .filter(
                AgentXRoutine.workspace_id == user["workspace_id"],
                AgentXRoutine.user_id == user["id"],
            )
            .order_by(AgentXRoutine.created_at.asc(), AgentXRoutine.id.asc())
            .all()
        )
