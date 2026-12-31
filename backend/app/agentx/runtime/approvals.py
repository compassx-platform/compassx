from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXTask

READ_NAMES = frozenset(
    {
        "catalog.search",
        "catalog.get",
        "sql.read",
        "draft.reply",
        "jobs.list",
        "jobs.get",
    }
)
READ_TOKENS = frozenset({"search", "get", "list", "read"})
WRITE_TOKENS = frozenset({"create", "update", "delete", "write", "run", "publish", "start", "cancel"})


def needs_approval(tool_name: str | None) -> bool:
    if not isinstance(tool_name, str):
        return True
    name = tool_name.strip()
    if not name:
        return True
    tokens = name.split(".")
    if any(token in WRITE_TOKENS for token in tokens):
        return True
    if name in READ_NAMES:
        return False
    if tokens[-1] in READ_TOKENS:
        return False
    return True


def create_approval(
    db: Session,
    user: dict,
    task: AgentXTask,
    action: str,
    target: str,
    summary: str,
    arguments: dict | None = None,
    tool_call_id: str | None = None,
) -> AgentXApproval:
    require_agentx_user(user)
    owned = load_owned(db, AgentXTask, task.id, user)
    approval = AgentXApproval(
        id=new_id("axa"),
        workspace_id=user["workspace_id"],
        user_id=user["id"],
        task_id=owned.id,
        action=action,
        target=target or "",
        summary=summary or "",
        status="pending",
    )
    owned.status = "waiting"
    steps = list(owned.steps or [])
    steps.append(
        {
            "kind": "approval",
            "approval_id": approval.id,
            "action": action,
            "target": target or "",
            "summary": summary or "",
            "arguments": dict(arguments) if isinstance(arguments, dict) else {},
            "tool_call_id": tool_call_id or "",
            "status": "pending",
        }
    )
    owned.steps = steps
    db.add(approval)
    db.commit()
    db.refresh(approval)
    db.refresh(owned)
    return approval
