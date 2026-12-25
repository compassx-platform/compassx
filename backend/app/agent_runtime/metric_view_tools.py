"""Nova tools for catalog metric views."""

from __future__ import annotations

from typing import Any

from app.catalog.metric_views.compile import compile_metric_view
from app.catalog.metric_views.service import get_metric_view, list_metric_views, payload
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml
from app.database import AccountSessionLocal, SystemSessionLocal
from app.governance.privileges import Privilege
from app.governance.resolver import load_permission_set
from app.governance.securable import Securable
from app.sql_warehouse.metric_auth import principal_for_user


def _actor(session) -> tuple[str, str]:
    workspace_id = str(getattr(session, "workspace_id", "") or "")
    user_id = str(getattr(session, "user_id", "") or getattr(session, "created_by", "") or "")
    return workspace_id, user_id


def _permissions(workspace_id: str, user_id: str):
    account_db = AccountSessionLocal()
    system_db = SystemSessionLocal()
    try:
        principal = principal_for_user(account_db, system_db, user_id, workspace_id)
        return load_permission_set(system_db, principal, workspace_id)
    finally:
        account_db.close()
        system_db.close()


async def run_metric_view_tool(session, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "draft_metric_view":
        existing = arguments.get("yaml_definition") or (
            'version: "1.1"\nsource: catalog.schema.table\nfields: []\nmeasures: []\n'
        )
        return {
            "draft": True,
            "request": arguments.get("request"),
            "yaml_definition": existing,
            "note": "Review this YAML, then call save_metric_view with confirm=true.",
        }
    workspace_id, user_id = _actor(session)
    if not workspace_id or not user_id:
        return {"error": "A workspace session is required."}
    permissions = _permissions(workspace_id, user_id)
    db = AccountSessionLocal()
    try:
        if name == "list_metric_views":
            rows = list_metric_views(db, arguments["catalog"], arguments["schema"])
            visible = [
                payload(row)
                for row in rows
                if permissions.can(
                    Privilege.BROWSE,
                    Securable.metric_view(row.catalog_name, row.schema_name, row.name),
                )
            ]
            return {"metric_views": visible}
        if name == "describe_metric_view":
            securable = Securable.metric_view(arguments["catalog"], arguments["schema"], arguments["name"])
            if not permissions.can(Privilege.BROWSE, securable):
                return {"error": "That metric view is not in this workspace."}
            view = get_metric_view(db, arguments["catalog"], arguments["schema"], arguments["name"])
            if view is None:
                return {"error": "That metric view is not in this workspace."}
            return payload(view)
        if name == "draft_metric_view":
            existing = arguments.get("yaml_definition") or (
                'version: "1.1"\nsource: catalog.schema.table\nfields: []\nmeasures: []\n'
            )
            return {
                "draft": True,
                "request": arguments.get("request"),
                "yaml_definition": existing,
                "note": "Review this YAML, then call save_metric_view with confirm=true.",
            }
        if name == "save_metric_view":
            if not arguments.get("confirm"):
                return {"saved": False, "reason": "Save requires confirm=true."}
            securable = Securable.metric_view(arguments["catalog"], arguments["schema"], arguments["name"])
            if not permissions.can(Privilege.EDIT, securable):
                return {"error": "You need EDIT on this metric view."}
            doc = parse_metric_view_yaml(arguments["yaml_definition"])
            view = get_metric_view(db, arguments["catalog"], arguments["schema"], arguments["name"])
            if view is None:
                return {"error": "That metric view is not in this workspace."}
            view.yaml_definition = arguments["yaml_definition"]
            try:
                compile_metric_view(view.catalog_name, view.schema_name, view.name, doc)
                view.compiled_ok = True
                view.compile_error = None
            except Exception as exc:
                view.compiled_ok = False
                view.compile_error = str(exc)
            db.commit()
            return {"saved": True, "metric_view": payload(view)}
        if name == "query_metric_view":
            return {"sql": arguments.get("sql"), "note": "Run this SQL with the sql_warehouse tool."}
        return {"error": f"{name} is not a metric view tool."}
    finally:
        db.close()
