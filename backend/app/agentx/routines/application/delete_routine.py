from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.models import AgentXRoutine


class DeleteRoutine:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, routine_id: str) -> None:
        require_agentx_user(user)
        routine = load_owned(self.db, AgentXRoutine, routine_id, user)
        self.db.delete(routine)
        self.db.commit()
