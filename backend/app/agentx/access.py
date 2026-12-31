from app.agentx.errors import access_denied, missing_object

ELIGIBLE_ROLES = {"admin", "workspace_admin", "workspace_developer"}

_OBJECT_NAMES = {
    "agentx_profiles": "profile",
    "agentx_channels": "channel",
    "agentx_messages": "message",
    "agentx_tasks": "task",
    "agentx_approvals": "approval",
    "agentx_briefs": "brief",
    "agentx_routines": "routine",
    "agentx_memory": "memory",
}


def require_agentx_user(user: dict) -> dict:
    if user.get("is_account_admin") or user.get("workspace_role") in ELIGIBLE_ROLES:
        return user
    access_denied()


def load_owned(db, model, row_id, user):
    row = (
        db.query(model)
        .filter(
            model.id == row_id,
            model.workspace_id == user["workspace_id"],
            model.user_id == user["id"],
        )
        .one_or_none()
    )
    if row is None:
        missing_object(_OBJECT_NAMES.get(model.__tablename__, model.__tablename__))
    return row
