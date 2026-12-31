from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.ai_gateway.models.provider import AIModelEndpoint


def _workspace_key(value) -> str | None:
    if value is None:
        return None
    return str(value)


def active_endpoints(db: Session, user: dict) -> list[AIModelEndpoint]:
    return (
        db.query(AIModelEndpoint)
        .filter(AIModelEndpoint.is_active.is_(True))
        .filter(
            (AIModelEndpoint.workspace_id == user["workspace_id"])
            | (AIModelEndpoint.workspace_id.is_(None))
        )
        .order_by(AIModelEndpoint.id.asc())
        .all()
    )


def default_model_endpoint_id(db: Session, user: dict) -> int | None:
    require_agentx_user(user)
    rows = active_endpoints(db, user)
    workspace_id = _workspace_key(user["workspace_id"])
    for row in rows:
        if row.is_default and _workspace_key(row.workspace_id) == workspace_id:
            return row.id
    for row in rows:
        if row.is_default and row.workspace_id is None:
            return row.id
    if rows:
        return rows[0].id
    return None


class ListModels:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict) -> list[dict]:
        require_agentx_user(user)
        return [
            {"id": row.id, "name": row.name, "is_default": bool(row.is_default)}
            for row in active_endpoints(self.db, user)
        ]
