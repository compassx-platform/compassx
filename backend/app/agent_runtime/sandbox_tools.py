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


def _runtime_guard(account_db, system_db, session):
    """Principal, workspace role, and guard for sandbox-hosted platform tools."""
    from app.governance.dependencies import Guard, _group_ids
    from app.governance.resolver import Principal, load_permission_set

    user_id = _session_actor(session)
    workspace_id = str(session.workspace_id)
    role = _workspace_role(account_db, system_db, workspace_id, user_id) if user_id else None
    principal = Principal(
        id=user_id or "",
        type="user",
        group_ids=_group_ids(account_db, user_id) if user_id else (),
        workspace_roles={workspace_id: role} if role else {},
    )
    guard = Guard(
        load_permission_set(system_db, principal, workspace_id),
        system_db,
        principal,
        workspace_id,
    )
    return guard, user_id, role


def _workspace_visible_catalog_names(account_db, workspace_id: str) -> set[str]:
    """Catalog names a workspace may list, matching CatalogMetadataAPI.list_catalogs."""
    from sqlalchemy import select

    from app.catalog.models import CatalogWorkspaceBinding, UnifiedCatalog

    stmt = (
        select(UnifiedCatalog.name)
        .order_by(UnifiedCatalog.name)
        .outerjoin(CatalogWorkspaceBinding)
        .where(
            (UnifiedCatalog.all_workspaces.is_(True))
            | (CatalogWorkspaceBinding.workspace_id == workspace_id)
        )
    )
    return set(account_db.scalars(stmt).all())


def _ontology_search_can(guard):
    from app.governance.privileges import Privilege
    from app.governance.securable import Securable
    from app.ontology.snippets.store import privilege_for, securable_for

    def can(action: str, catalog: str, schema: str, name: str, kind: str) -> bool:
        if action != "USE_CATALOG":
            return False
        if not guard.can(Privilege.USE, Securable.catalog_(catalog)):
            return False
        if not guard.can(Privilege.USE, Securable.schema_(catalog, schema)):
            return False
        try:
            return guard.can(privilege_for(kind), securable_for(kind, catalog, schema, name))
        except KeyError:
            return False

    return can


def _domain_row(domain) -> dict[str, Any]:
    return {
        "id": domain.id,
        "workspace_id": domain.workspace_id,
        "parent_id": domain.parent_id,
        "name": domain.name,
        "display_name": domain.display_name,
        "subtitle": domain.subtitle,
        "description": domain.description,
        "status": domain.status,
        "is_general": domain.is_general,
        "depth": domain.depth,
    }


async def ontology_search_tool(session, arguments: dict[str, Any]) -> dict[str, Any]:
    question = str((arguments or {}).get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="A question is required.")
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        return {"hits": [], "message": "Nova cannot search ontology until the person sends a message from Agent Runtime."}
    from app.database import AccountSessionLocal, SystemSessionLocal
    from app.ontology.context.search import search_context

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        workspace_id = str(session.workspace_id)
        guard, _, role = _runtime_guard(account_db, system_db, session)
        role = role or ""
        def _can_edit_page(page) -> bool:
            from app.governance.privileges import Privilege
            from app.governance.securable import Securable

            securable = Securable.page(page.catalog_name, page.schema_name, page.name)
            return guard.can(Privilege.EDIT, securable) or guard.can(Privilege.MANAGE, securable)

        hits = search_context(
            account_db,
            workspace_id,
            user_id,
            role,
            question,
            str(session.id),
            can=_ontology_search_can(guard),
            visible_catalogs=_workspace_visible_catalog_names(account_db, workspace_id),
            can_edit_page=_can_edit_page,
        )
        account_db.commit()
        return {"hits": hits}
    finally:
        account_db.close()
        system_db.close()


async def ontology_list_domains_tool(session, arguments: dict[str, Any]) -> dict[str, Any]:
    _ = arguments
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        return {"domains": []}
    from app.database import AccountSessionLocal, SystemSessionLocal
    from app.ontology.context.search import list_domains

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        _, _, role = _runtime_guard(account_db, system_db, session)
        rows = list_domains(account_db, str(session.workspace_id), user_id, role or "")
        return {"domains": [_domain_row(domain) for domain in rows]}
    finally:
        account_db.close()
        system_db.close()


async def ontology_get_asset_info_tool(session, arguments: dict[str, Any]) -> dict[str, Any]:
    from sqlalchemy.orm import joinedload

    from app.catalog.models import UnifiedCatalogNotebook, UnifiedCatalogSchema, UnifiedCatalogTable
    from app.governance.privileges import Privilege
    from app.governance.securable import Securable
    from app.ontology.context.models import OntologyPage
    from app.ontology.context.pages import PageError, UNAVAILABLE_MESSAGE, visible_page

    asset_kind = str((arguments or {}).get("asset_kind") or "").strip().lower()
    asset_id = str((arguments or {}).get("asset_id") or "").strip()
    if not asset_kind or not asset_id:
        raise HTTPException(status_code=400, detail="asset_kind and asset_id are required.")
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        return {"message": "That asset is not available."}
    from app.database import AccountSessionLocal, SystemSessionLocal

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        workspace_id = str(session.workspace_id)
        guard, _, role = _runtime_guard(account_db, system_db, session)
        role = role or ""
        if asset_kind == "page":
            from app.catalog.pages.service import get_page_by_id, page_visible_to

            catalog_page = get_page_by_id(account_db, asset_id)
            if catalog_page is not None:
                securable = Securable.page(
                    catalog_page.catalog_name, catalog_page.schema_name, catalog_page.name
                )
                if not page_visible_to(
                    catalog_page,
                    user_id=user_id,
                    can_browse=guard.can(Privilege.BROWSE, securable),
                    can_edit=guard.can(Privilege.EDIT, securable)
                    or guard.can(Privilege.MANAGE, securable),
                ):
                    return {"message": UNAVAILABLE_MESSAGE}
                return {
                    "asset_kind": "page",
                    "id": catalog_page.id,
                    "title": catalog_page.title,
                    "body": catalog_page.body,
                }
            page = account_db.get(OntologyPage, asset_id)
            if page is None or page.workspace_id != workspace_id:
                return {"message": "That asset is not available."}
            try:
                visible_page(account_db, page, user_id=user_id, role=role)
            except PageError:
                return {"message": UNAVAILABLE_MESSAGE}
            return {"asset_kind": "page", "id": page.id, "title": page.title, "body": page.body}
        if asset_kind == "table":
            table = (
                account_db.query(UnifiedCatalogTable)
                .options(
                    joinedload(UnifiedCatalogTable.schema).joinedload(UnifiedCatalogSchema.catalog),
                    joinedload(UnifiedCatalogTable.columns),
                )
                .filter(UnifiedCatalogTable.id == asset_id)
                .first()
            )
            if table is None or table.schema is None or table.schema.catalog is None:
                return {"message": "That asset is not available."}
            catalog = table.schema.catalog
            visible_catalogs = _workspace_visible_catalog_names(account_db, workspace_id)
            if not guard.can(
                Privilege.BROWSE,
                Securable.table(catalog.name, table.schema.name, table.name),
            ):
                return {"message": "That asset is not available."}
            if catalog.name not in visible_catalogs:
                return {"message": "That asset is not available."}
            columns = sorted(table.columns or [], key=lambda column: column.ordinal)
            return {
                "asset_kind": "table",
                "id": table.id,
                "columns": [{"name": column.name, "data_type": column.data_type} for column in columns],
                "comment": table.description or "",
            }
        if asset_kind == "notebook":
            notebook = account_db.get(UnifiedCatalogNotebook, asset_id)
            if notebook is None:
                return {"message": "That asset is not available."}
            visible_catalogs = _workspace_visible_catalog_names(account_db, workspace_id)
            if not guard.can(
                Privilege.BROWSE,
                Securable.notebook(notebook.catalog_name, notebook.schema_name, notebook.name),
            ):
                return {"message": "That asset is not available."}
            if notebook.catalog_name not in visible_catalogs:
                return {"message": "That asset is not available."}
            return {"asset_kind": "notebook", "id": notebook.id, "name": notebook.name}
        return {"message": "That asset is not available."}
    finally:
        account_db.close()
        system_db.close()


async def ontology_create_page_tool(session, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.catalog.pages.service import PageError, create_page, default_placement
    from app.governance.privileges import Privilege
    from app.governance.securable import Securable

    title = str((arguments or {}).get("title") or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="title is required.")
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        raise HTTPException(status_code=400, detail="A runtime user is required.")
    description = (arguments or {}).get("description")
    body = (arguments or {}).get("body")
    synonyms = (arguments or {}).get("synonyms")
    if synonyms is not None and not isinstance(synonyms, list):
        synonyms = None
    catalog_name = str((arguments or {}).get("catalog_name") or "").strip()
    schema_name = str((arguments or {}).get("schema_name") or "").strip()
    name = str((arguments or {}).get("name") or "").strip() or None
    from app.database import AccountSessionLocal, SystemSessionLocal

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        guard, _, _role = _runtime_guard(account_db, system_db, session)
        try:
            if not catalog_name or not schema_name:
                catalog_name, schema_name = default_placement(
                    account_db, str(session.workspace_id)
                )
            if not guard.can(Privilege.CREATE, Securable.schema_(catalog_name, schema_name)):
                return {"message": "You cannot create a page in this schema."}
            page = create_page(
                account_db,
                catalog_name=catalog_name,
                schema_name=schema_name,
                name=name,
                title=title,
                description=str(description) if description is not None else None,
                body=str(body) if body is not None else None,
                synonyms=synonyms,
                owner=user_id,
            )
            claim = getattr(guard, "claim_ownership", None)
            if callable(claim):
                claim(Securable.page(catalog_name, schema_name, page.name))
        except PageError as exc:
            return {"message": str(exc)}
        account_db.commit()
        return {
            "id": page.id,
            "status": page.status,
            "catalog_name": page.catalog_name,
            "schema_name": page.schema_name,
            "name": page.name,
        }
    finally:
        account_db.close()
        system_db.close()


async def ontology_submit_feedback_tool(session, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.ontology.context.search import submit_feedback

    cited = (arguments or {}).get("cited")
    if not isinstance(cited, list):
        raise HTTPException(status_code=400, detail="cited is required.")
    useful = (arguments or {}).get("useful")
    if useful is not None and not isinstance(useful, bool):
        useful = None
    user_id = _session_actor(session)
    if not user_id or not session.workspace_id:
        return {"message": "No feedback row exists for this turn."}
    from app.database import AccountSessionLocal, SystemSessionLocal

    if AccountSessionLocal is None or SystemSessionLocal is None:
        raise HTTPException(status_code=503, detail="Database is unavailable.")
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        try:
            submit_feedback(
                account_db,
                str(session.workspace_id),
                user_id,
                str(session.id),
                cited,
                useful,
            )
        except ValueError as exc:
            return {"message": str(exc)}
        account_db.commit()
        return {"ok": True}
    finally:
        account_db.close()
        system_db.close()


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
    if name == "ontology_search":
        return await ontology_search_tool(session, arguments)
    if name == "ontology_list_domains":
        return await ontology_list_domains_tool(session, arguments)
    if name == "ontology_get_asset_info":
        return await ontology_get_asset_info_tool(session, arguments)
    if name == "ontology_create_page":
        return await ontology_create_page_tool(session, arguments)
    if name == "ontology_submit_feedback":
        return await ontology_submit_feedback_tool(session, arguments)
    if name in {
        "list_metric_views",
        "describe_metric_view",
        "draft_metric_view",
        "save_metric_view",
        "query_metric_view",
    }:
        from app.agent_runtime.metric_view_tools import run_metric_view_tool
        return await run_metric_view_tool(session, name, arguments)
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
