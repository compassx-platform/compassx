"""Host adapter for Nova platform tools invoked from an isolated sandbox."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException, Request

from app.agent_runtime.service import agent_runtime_service
from sandbox_nova.tools.platform import INFRA_TOOL_NAMES, PLATFORM_TOOL_NAMES

logger = logging.getLogger(__name__)

LOCAL_ONLY = {"python_code", "run_shell", "list_files", "read_file", "write_file"}


def file_task_from_session(session, arguments: dict[str, Any], service=None) -> dict[str, Any]:
    """File a draft task linked to the session the person is already in."""
    from app.agent_runtime.models import CreateAgentTaskRequest
    from app.agent_runtime import tasks as agent_tasks

    title = str((arguments or {}).get("title") or "").strip()
    brief = str((arguments or {}).get("brief") or (arguments or {}).get("description") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="A task title is required.")
    task = agent_tasks.create_task(
        service or agent_runtime_service,
        CreateAgentTaskRequest(
            title=title,
            brief=brief,
            project_id=session.project_id,
            source_session_id=session.id,
            agent_type=session.agent_type or "nova",
            llm_model=session.llm_model,
            actor="agent",
        ),
        workspace_id=session.workspace_id,
    )
    return {
        "task_id": task.id,
        "title": task.title,
        "stage": task.stage,
        "source_session_id": task.source_session_id,
        "message": "Filed as a draft. It stays in Tasks until a person marks it ready.",
    }


def resolve_sandbox_workspace(request: Request) -> str:
    auth = (request.headers.get("Authorization") or "").strip()
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Sandbox token required.")
    token = auth[7:].strip()
    if token.startswith("cx_gw_ws_"):
        from app.services.sandbox_credentials import workspace_id_for_gateway_token

        workspace_id = workspace_id_for_gateway_token(token)
        if not workspace_id:
            raise HTTPException(status_code=401, detail="Invalid gateway token.")
        return workspace_id
    header = (request.headers.get("X-Workspace-Id") or "").strip()
    if header:
        return header
    raise HTTPException(status_code=401, detail="Invalid sandbox identity.")


def _workspace_role(account_db, system_db, workspace_id: str, user_id: str) -> str | None:
    """Match the workspace sign-in rule: membership, then a role assignment."""
    from app.workspace.models import WorkspaceMembership

    membership = (
        account_db.query(WorkspaceMembership)
        .filter(
            WorkspaceMembership.workspace_id == workspace_id,
            WorkspaceMembership.principal_id == user_id,
        )
        .first()
    )
    if membership is not None and membership.role:
        return membership.role
    from app.user_manager.models.system_models import UmWorkspaceRoleAssignment

    assignment = (
        system_db.query(UmWorkspaceRoleAssignment)
        .filter(
            UmWorkspaceRoleAssignment.workspace_id == workspace_id,
            UmWorkspaceRoleAssignment.principal_id == user_id,
        )
        .first()
    )
    return assignment.role_id if assignment is not None else None


def _session_actor(session) -> str | None:
    for message in reversed(session.messages or []):
        if getattr(message, "role", None) == "user" and getattr(message, "actor_id", None):
            return str(message.actor_id)
    return None


def answer_payload(conversation: dict) -> dict:
    """The part of an Ask turn Nova shows in the runtime chat."""
    assistant = None
    for row in reversed(conversation.get("messages") or []):
        if row.get("role") == "assistant":
            assistant = row
            break
    if not assistant:
        return {"answer": "Ask could not answer from the data.", "kind": "error"}
    result = assistant.get("result") or {}
    trace = assistant.get("trace") or {}
    search = trace.get("search") or {}
    rows = result.get("rows") or []
    return {
        "answer": assistant.get("content") or "",
        "kind": assistant.get("kind") or "",
        "agent_name": assistant.get("agent_name") or "",
        "sql": assistant.get("sql") or "",
        "columns": result.get("columns") or [],
        "rows": rows[:30],
        "row_count": len(rows),
        "chart": trace.get("chart") or "",
        "choice": trace.get("choice") or "",
        "options": [
            {"id": item.get("id"), "name": item.get("name")}
            for item in (trace.get("options") or [])
            if isinstance(item, dict)
        ],
        "snippets": [item.get("text") for item in (trace.get("snippets") or [])[:8] if isinstance(item, dict)],
        "tables": [item.get("name") for item in (search.get("tables") or [])[:8] if isinstance(item, dict)],
    }


async def answer_from_data(session, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run one data answer as the person who sent the runtime message."""
    question = str((arguments or {}).get("question") or "").strip()
    choice_id = str((arguments or {}).get("choice_id") or "").strip() or None
    if not question and not choice_id:
        raise HTTPException(status_code=400, detail="A question is required.")
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        return {
            "answer": "Nova cannot answer from the data until the person sends the question from Agent Runtime.",
            "kind": "error",
        }
    from app.ask.service import send_message
    from app.database import AccountSessionLocal, SystemSessionLocal
    from app.governance.dependencies import Guard, _group_ids
    from app.governance.resolver import Principal, load_permission_set

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        role = _workspace_role(account_db, system_db, str(session.workspace_id), user_id)
        principal = Principal(
            id=user_id,
            type="user",
            group_ids=_group_ids(account_db, user_id),
            workspace_roles={str(session.workspace_id): role} if role else {},
        )
        guard = Guard(
            load_permission_set(system_db, principal, str(session.workspace_id)),
            system_db,
            principal,
            str(session.workspace_id),
        )
        conversation = await send_message(
            system_db=system_db,
            account_db=account_db,
            guard=guard,
            user_id=user_id,
            content=question,
            conversation_id=None,
            choice_id=choice_id,
            conversation_key=f"runtime:{session.id}",
        )
        return answer_payload(conversation)
    finally:
        account_db.close()
        system_db.close()


def _caller_can_inspect(session) -> bool:
    from app.infra.reader import inspection_allowed

    user_id = _session_actor(session)
    if not user_id or not session.workspace_id or str(user_id).startswith("id_app_"):
        return False
    from app.database import AccountSessionLocal, SystemSessionLocal

    if AccountSessionLocal is None or SystemSessionLocal is None:
        return False
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        from app.user_manager.dependencies import get_effective_account_role
        from app.user_manager.models.account_models import UmUser

        user = account_db.query(UmUser).filter(UmUser.id == user_id).first()
        account_admin = False
        if user is not None:
            account_admin = get_effective_account_role(user.id, user.account_id, account_db) == "account_admin"
        role = _workspace_role(account_db, system_db, str(session.workspace_id), user_id)
        return inspection_allowed(role, account_admin)
    finally:
        account_db.close()
        system_db.close()


async def run_infra_tool(session, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Read the platform deployment. The sandbox never receives a cluster credential."""
    from app.infra.reader import InfraAccessError, REFUSAL, platform_diagnose, platform_logs, platform_status

    if not _caller_can_inspect(session):
        return {"reason": REFUSAL, "allowed": False}
    service = str((arguments or {}).get("service") or "").strip() or None
    try:
        if name == "infra_status":
            return platform_status()
        if name == "infra_diagnose":
            return platform_diagnose(service)
        if name == "infra_logs":
            if not service:
                return {"reason": "A platform service name is required.", "text": ""}
            return platform_logs(
                service,
                tail=(arguments or {}).get("tail"),
                previous=bool((arguments or {}).get("previous")),
            )
    except InfraAccessError as exc:
        return {"reason": exc.sentence, "error": True}
    return {"reason": f"{name} is not an infra tool.", "error": True}


async def execute_platform_tool(request: Request, body: dict[str, Any]) -> dict[str, Any]:
    name = str(body.get("name") or "").strip()
    if name in LOCAL_ONLY or name not in PLATFORM_TOOL_NAMES:
        raise HTTPException(status_code=403, detail=f"Tool '{name}' cannot run on the host.")
    workspace_id = resolve_sandbox_workspace(request)
    session_id = str(body.get("session_id") or request.headers.get("X-CompassX-Runtime-Session") or "").strip()
    session = agent_runtime_service.get_session(session_id) if session_id else None
    if not session:
        raise HTTPException(status_code=404, detail="Runtime session not found for this sandbox.")
    if session.workspace_id and session.workspace_id != workspace_id:
        raise HTTPException(status_code=403, detail="Sandbox token does not match this session.")
    from app.agent_runtime.nova import ensure_nova_agent
    from app.agents.services.agent.tool_executor import execute_tool
    from app.database import SystemSessionLocal

    arguments = body.get("arguments") if isinstance(body.get("arguments"), dict) else {}
    agent_type = (session.agent_type or "").lower().strip()
    if agent_type == "infra":
        if name not in INFRA_TOOL_NAMES:
            raise HTTPException(status_code=403, detail=f"Tool '{name}' is not available to Infra.")
        return await run_infra_tool(session, name, arguments)
    if name in INFRA_TOOL_NAMES:
        raise HTTPException(status_code=403, detail=f"Tool '{name}' is only available to Infra.")
    if SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="System database is unavailable.")
    if name == "file_task":
        return file_task_from_session(session, arguments)
    if name == "answer_from_data":
        return await answer_from_data(session, arguments)
    db = SystemSessionLocal()
    try:
        agent = ensure_nova_agent(db, session.workspace_id)
        result = await execute_tool(
            name,
            arguments,
            agent,
            db,
            runtime_context={"sandbox_id": session.sandbox_id, "runtime_session_id": session.id},
        )
        return result
    finally:
        db.close()
