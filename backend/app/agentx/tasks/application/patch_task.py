from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.models import AgentXTask
from app.agentx.tasks.application.create_task import _clean_title

_STATUSES = frozenset({"active", "waiting", "saved", "done", "failed"})


class PatchTask:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, task_id: str, **updates) -> AgentXTask:
        require_agentx_user(user)
        task = load_owned(self.db, AgentXTask, task_id, user)
        if "title" in updates:
            task.title = _clean_title(updates["title"])
        if "status" in updates:
            if updates["status"] not in _STATUSES:
                raise HTTPException(status_code=400, detail="Task status is invalid.")
            task.status = updates["status"]
        if "steps" in updates:
            raise HTTPException(status_code=400, detail="Task steps cannot be replaced.")
        self.db.commit()
        self.db.refresh(task)
        return task
