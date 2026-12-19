"""Domain tree operations for workspace ontology context."""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ontology.context.models import OntologyDomain, OntologyDomainAsset

GENERAL_MESSAGE = "The General domain stays as it is."
WORKSPACE_MESSAGE = "Choose a domain in this workspace."

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")


class DomainError(Exception):
    """Raised when a domain operation violates ontology rules."""


def ensure_general(db: Session, workspace_id: str) -> OntologyDomain:
    existing = (
        db.execute(
            select(OntologyDomain).where(
                OntologyDomain.workspace_id == workspace_id,
                OntologyDomain.is_general.is_(True),
            )
        )
        .scalars()
        .first()
    )
    if existing is not None:
        return existing

    conflicting_root = (
        db.execute(
            select(OntologyDomain).where(
                OntologyDomain.workspace_id == workspace_id,
                OntologyDomain.parent_id.is_(None),
                OntologyDomain.is_general.is_(False),
                func.lower(OntologyDomain.name) == "general",
            )
        )
        .scalars()
        .first()
    )
    if conflicting_root is not None:
        raise DomainError(GENERAL_MESSAGE)

    domain = OntologyDomain(
        workspace_id=workspace_id,
        parent_id=None,
        name="General",
        is_general=True,
        status="published",
        depth=1,
        created_by="system",
    )
    db.add(domain)
    db.flush()
    return domain


def _validate_name(name: str) -> None:
    if not NAME.fullmatch(name):
        raise DomainError("Choose a domain name that starts with a letter.")


def _reject_general_name(name: str) -> None:
    if name.lower() == "general":
        raise DomainError(GENERAL_MESSAGE)


def _sibling_clause(workspace_id: str, parent_id: str | None):
    clause = OntologyDomain.workspace_id == workspace_id
    if parent_id is None:
        return clause & OntologyDomain.parent_id.is_(None)
    return clause & (OntologyDomain.parent_id == parent_id)


def _assert_sibling_name_unique(
    db: Session,
    workspace_id: str,
    parent_id: str | None,
    name: str,
    *,
    exclude_id: str | None = None,
) -> None:
    query = select(OntologyDomain).where(_sibling_clause(workspace_id, parent_id))
    if exclude_id is not None:
        query = query.where(OntologyDomain.id != exclude_id)
    lowered = name.lower()
    for sibling in db.execute(query).scalars():
        if sibling.name.lower() == lowered:
            raise DomainError("A domain with this name already exists here.")


def create_domain(
    db: Session,
    workspace_id: str,
    *,
    name: str,
    parent_id: str | None,
    actor: str,
) -> OntologyDomain:
    _validate_name(name)
    _reject_general_name(name)

    depth = 1
    if parent_id is not None:
        parent = db.get(OntologyDomain, parent_id)
        if parent is None or parent.workspace_id != workspace_id:
            raise DomainError(WORKSPACE_MESSAGE)
        if parent.is_general:
            raise DomainError(GENERAL_MESSAGE)
        depth = parent.depth + 1

    if depth > 5:
        raise DomainError("A domain can be nested five levels deep.")

    _assert_sibling_name_unique(db, workspace_id, parent_id, name)

    domain = OntologyDomain(
        workspace_id=workspace_id,
        parent_id=parent_id,
        name=name,
        status="draft",
        depth=depth,
        created_by=actor,
    )
    db.add(domain)
    db.flush()
    return domain


def rename_domain(db: Session, domain: OntologyDomain, name: str) -> OntologyDomain:
    if domain.is_general:
        raise DomainError(GENERAL_MESSAGE)
    _validate_name(name)
    _reject_general_name(name)
    _assert_sibling_name_unique(
        db, domain.workspace_id, domain.parent_id, name, exclude_id=domain.id
    )
    domain.name = name
    db.flush()
    return domain


def set_draft(db: Session, domain: OntologyDomain) -> OntologyDomain:
    if domain.is_general:
        raise DomainError(GENERAL_MESSAGE)
    domain.status = "draft"
    db.flush()
    return domain


def delete_domain(db: Session, domain: OntologyDomain) -> None:
    if domain.is_general:
        raise DomainError(GENERAL_MESSAGE)
    db.delete(domain)
    db.flush()


def list_domain_assets(db: Session, domain: OntologyDomain) -> list[OntologyDomainAsset]:
    child_ids = (
        db.execute(
            select(OntologyDomain.id).where(
                OntologyDomain.parent_id == domain.id,
                OntologyDomain.workspace_id == domain.workspace_id,
            )
        )
        .scalars()
        .all()
    )
    domain_ids = [domain.id, *child_ids]
    return (
        db.execute(select(OntologyDomainAsset).where(OntologyDomainAsset.domain_id.in_(domain_ids)))
        .scalars()
        .all()
    )