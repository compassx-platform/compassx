"""Workspace and domain grant checks for ontology context."""

from __future__ import annotations

from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ontology.context.models import OntologyDomain, OntologyGrant

GRANT_MESSAGE = "You cannot change this domain."
ALLOWED_PERMISSIONS = frozenset({"manage_domain", "manage_pages", "certify"})
MAX_ANCESTOR_DEPTH = 5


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
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        if row in db:
            db.expunge(row)
        raise GrantError(GRANT_MESSAGE) from None
    return row


def _stored_domain_id_matches_workspace(
    db: Session, workspace_id: str, domain_id: str
) -> bool:
    domain = db.get(OntologyDomain, domain_id)
    if domain is None:
        return True
    return domain.workspace_id == workspace_id


def _ancestor_ids(db: Session, workspace_id: str, domain_id: str) -> set[str]:
    domain = db.get(OntologyDomain, domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        return set()
    ancestors: set[str] = set()
    seen: set[str] = {domain.id}
    current: OntologyDomain | None = domain
    while current is not None and current.parent_id is not None and len(ancestors) < MAX_ANCESTOR_DEPTH:
        parent_id = current.parent_id
        if parent_id in seen:
            break
        seen.add(parent_id)
        parent = db.get(OntologyDomain, parent_id)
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
        return _stored_domain_id_matches_workspace(db, workspace_id, requested_domain_id)
    if not _stored_domain_id_matches_workspace(db, workspace_id, requested_domain_id):
        return False
    return grant_domain_id in _ancestor_ids(db, workspace_id, requested_domain_id)


def has_grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    permission: str,
    domain_id: str | None,
) -> bool:
    if permission not in ALLOWED_PERMISSIONS:
        return False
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


def load_principal_grants(
    db: Session, workspace_id: str, user_id: str
) -> list[OntologyGrant]:
    return list(
        db.execute(
            select(OntologyGrant).where(
                OntologyGrant.workspace_id == workspace_id,
                OntologyGrant.principal_id == user_id,
            )
        ).scalars()
    )


def load_principal_grant_context(
    db: Session,
    workspace_id: str,
    user_id: str,
    workspace_domains: list[OntologyDomain],
) -> tuple[list[OntologyGrant], dict[str, OntologyDomain]]:
    grants = load_principal_grants(db, workspace_id, user_id)
    domains_by_id = {domain.id: domain for domain in workspace_domains}
    extra_ids = {
        grant.domain_id
        for grant in grants
        if grant.domain_id is not None and grant.domain_id not in domains_by_id
    }
    if extra_ids:
        for domain in db.execute(
            select(OntologyDomain).where(OntologyDomain.id.in_(extra_ids))
        ).scalars():
            domains_by_id[domain.id] = domain
    return grants, domains_by_id


def _ancestor_ids_in_memory(
    workspace_id: str,
    domain_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> set[str]:
    domain = domains_by_id.get(domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        return set()
    ancestors: set[str] = set()
    seen: set[str] = {domain.id}
    current: OntologyDomain | None = domain
    while (
        current is not None
        and current.parent_id is not None
        and len(ancestors) < MAX_ANCESTOR_DEPTH
    ):
        parent_id = current.parent_id
        if parent_id in seen:
            break
        seen.add(parent_id)
        parent = domains_by_id.get(parent_id)
        if parent is None or parent.workspace_id != workspace_id:
            break
        ancestors.add(parent.id)
        current = parent
    return ancestors


def _stored_domain_matches_workspace_in_memory(
    workspace_id: str,
    domain_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> bool:
    domain = domains_by_id.get(domain_id)
    if domain is None:
        return True
    return domain.workspace_id == workspace_id


def grant_matches_domain_in_memory(
    workspace_id: str,
    grant_domain_id: str | None,
    requested_domain_id: str | None,
    domains_by_id: dict[str, OntologyDomain],
) -> bool:
    if grant_domain_id is None:
        return True
    if requested_domain_id is None:
        return False
    if grant_domain_id == requested_domain_id:
        return _stored_domain_matches_workspace_in_memory(
            workspace_id, requested_domain_id, domains_by_id
        )
    if not _stored_domain_matches_workspace_in_memory(
        workspace_id, requested_domain_id, domains_by_id
    ):
        return False
    return grant_domain_id in _ancestor_ids_in_memory(
        workspace_id, requested_domain_id, domains_by_id
    )


def principal_has_grant(
    grants: list[OntologyGrant],
    role: str,
    permission: str,
    domain_id: str | None,
    workspace_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> bool:
    if permission not in ALLOWED_PERMISSIONS:
        return False
    if role == "workspace_admin":
        return True
    for row in grants:
        if row.permission != permission:
            continue
        if domain_id is None:
            if row.domain_id is None:
                return True
        elif grant_matches_domain_in_memory(
            workspace_id, row.domain_id, domain_id, domains_by_id
        ):
            return True
    return False


def build_grant_checker(
    grants: list[OntologyGrant],
    role: str,
    workspace_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> Callable[[str, str | None], bool]:
    cache: dict[tuple[str, str | None], bool] = {}

    def checker(permission: str, domain_id: str | None) -> bool:
        key = (permission, domain_id)
        if key not in cache:
            cache[key] = principal_has_grant(
                grants, role, permission, domain_id, workspace_id, domains_by_id
            )
        return cache[key]

    return checker