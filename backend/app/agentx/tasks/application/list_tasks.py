from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXTask
from app.agentx.profile.application.get_profile import GetProfile


class ListTasks:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> list[AgentXTask]:
        require_agentx_user(user)
        GetProfile(self.db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
        return (
            self.db.query(AgentXTask)
            .filter(
                AgentXTask.workspace_id == user["workspace_id"],
                AgentXTask.user_id == user["id"],
            )
            .order_by(AgentXTask.updated_at.desc(), AgentXTask.id.desc())
            .all()
        )
