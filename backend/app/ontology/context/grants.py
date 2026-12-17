"""Workspace and domain grant checks for ontology context."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ontology.context.models import OntologyDomain, OntologyGrant

GRANT_MESSAGE = "You cannot change this domain."
ALLOWED_PERMISSIONS = frozenset({"manage_domain", "manage_pages", "certify"})


class GrantError(Exception):
    """Raised when a grant operation is denied or invalid."""


def grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    permission: str,
    *,
    domain_id: str | None,
) -> OntologyGrant:
    if permission not in ALLOWED_PERMISSIONS:
        raise GrantError(GRANT_MESSAGE)
    row = OntologyGrant(
        workspace_id=workspace_id,
        principal_id=user_id,
        permission=permission,
        domain_id=domain_id,
    )
    db.add(row)
    db.flush()
    return row


def _ancestor_ids(db: Session, workspace_id: str, domain_id: str) -> set[str]:
    domain = db.get(OntologyDomain, domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        return set()
    ancestors: set[str] = set()
    current: OntologyDomain | None = domain
    while current is not None and current.parent_id is not None:
        parent = db.get(OntologyDomain, current.parent_id)
        if parent is None or parent.workspace_id != workspace_id:
            break
        ancestors.add(parent.id)
        current = parent
    return ancestors


def _grant_matches_domain(
    db: Session,
    workspace_id: str,
    grant_domain_id: str | None,
    requested_domain_id: str | None,
) -> bool:
    if grant_domain_id is None:
        return True
    if requested_domain_id is None:
        return False
    if grant_domain_id == requested_domain_id:
        return True
    return grant_domain_id in _ancestor_ids(db, workspace_id, requested_domain_id)


def has_grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    permission: str,
    domain_id: str | None,
) -> bool:
    if role == "workspace_admin":
        return True
    rows = db.execute(
        select(OntologyGrant).where(
            OntologyGrant.workspace_id == workspace_id,
            OntologyGrant.principal_id == user_id,
            OntologyGrant.permission == permission,
        )
    ).scalars()
    for row in rows:
        if domain_id is None:
            if row.domain_id is None:
                return True
        elif _grant_matches_domain(db, workspace_id, row.domain_id, domain_id):
            return True
    return False


def require_grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    permission: str,
    domain_id: str | None,
) -> None:
    if not has_grant(db, workspace_id, user_id, role, permission, domain_id):
        raise GrantError(GRANT_MESSAGE)