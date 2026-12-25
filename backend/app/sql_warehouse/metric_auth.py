"""Load governance principals for metric view queries."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from app.governance.dependencies import _group_ids, get_principal
from app.governance.privileges import Privilege
from app.governance.resolver import Principal, load_permission_set
from app.governance.securable import Securable
from app.user_manager.models.system_models import UmWorkspaceRoleAssignment


def request_principal(request: Request, account_db: Session) -> Principal:
    return get_principal(request, account_db)


def principal_for_user(
    account_db: Session, system_db: Session, user_id: str, workspace_id: str
) -> Principal:
    is_admin = False
    try:
        from sqlalchemy import text
        row = account_db.execute(
            text("SELECT role FROM um_account_principals WHERE id = :id"),
            {"id": user_id},
        ).first()
        is_admin = bool(row and row[0] == "account_admin")
    except Exception:
        is_admin = False
    assignment = (
        system_db.query(UmWorkspaceRoleAssignment)
        .filter(
            UmWorkspaceRoleAssignment.workspace_id == workspace_id,
            UmWorkspaceRoleAssignment.principal_id == user_id,
        )
        .first()
    )
    role = assignment.role_id if assignment is not None else None
    if is_admin and not role:
        role = "workspace_admin"
    return Principal(
        id=user_id,
        type="user",
        is_account_admin=is_admin,
        group_ids=_group_ids(account_db, user_id),
        workspace_roles={workspace_id: role} if role else {},
    )


def metric_select_checker(permissions):
    def _can(catalog: str, schema: str, name: str) -> bool:
        return permissions.can(Privilege.SELECT, Securable.metric_view(catalog, schema, name))

    return _can


def executor_metric_kwargs(
    account_db: Session, system_db: Session, user_id: str, workspace_id: str | None
) -> dict:
    from app.sql_warehouse.query.metric_gate import workspace_metric_view_refs

    workspace = workspace_id or ""
    principal = principal_for_user(account_db, system_db, user_id, workspace)
    permissions = load_permission_set(system_db, principal, workspace)
    return {
        "workspace_id": workspace_id,
        "metric_views": workspace_metric_view_refs(account_db, workspace),
        "account_db": account_db,
        "can_select_metric": metric_select_checker(permissions),
    }
