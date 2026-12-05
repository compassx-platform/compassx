def _bind():
    import app.user_manager.http.account.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def _text(value) -> str:
    return value.value if hasattr(value, "value") else str(value)


def get_user(
    user_id: str,
    admin: UmUser = Depends(require_um_account_admin),
    account_db: Session = Depends(get_account_db),
    system_db: Session = Depends(get_system_db),
):
    user = account_db.query(UmUser).filter(
        UmUser.id == user_id,
        UmUser.account_id == admin.account_id,
    ).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    memberships = account_db.query(UmGroupMember).filter(UmGroupMember.user_id == user.id).all()
    group_ids = [membership.group_id for membership in memberships]
    groups = (
        account_db.query(UmGroup).filter(UmGroup.id.in_(group_ids)).order_by(UmGroup.name).all()
        if group_ids else []
    )

    assignments = system_db.query(UmWorkspaceRoleAssignment).filter(
        UmWorkspaceRoleAssignment.principal_id == user.id,
        UmWorkspaceRoleAssignment.principal_type == "user",
    ).all()
    workspace_ids = [assignment.workspace_id for assignment in assignments]
    from app.workspace.models import Workspace
    workspace_rows = (
        account_db.query(Workspace).filter(Workspace.id.in_(workspace_ids)).all()
        if workspace_ids else []
    )
    workspaces_by_id = {workspace.id: workspace for workspace in workspace_rows}

    return UserDetailOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        status=_text(user.status),
        account_role=get_effective_account_role(user.id, user.account_id, account_db),
        auth_provider=_text(user.auth_provider),
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        groups=[UserGroupOut(id=group.id, name=group.name) for group in groups],
        workspaces=[
            UserWorkspaceOut(
                workspace_id=assignment.workspace_id,
                name=getattr(workspaces_by_id.get(assignment.workspace_id), "name", None),
                slug=getattr(workspaces_by_id.get(assignment.workspace_id), "slug", None),
                status=getattr(workspaces_by_id.get(assignment.workspace_id), "status", None),
                role_id=assignment.role_id,
                is_default=bool(assignment.is_default),
                granted_at=assignment.granted_at,
            )
            for assignment in assignments
        ],
    )
