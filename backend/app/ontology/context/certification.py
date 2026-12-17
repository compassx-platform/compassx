"""Workspace asset certification for ontology context."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ontology.context.grants import GRANT_MESSAGE, GrantError, has_grant
from app.ontology.context.models import OntologyCertification

ALLOWED_KINDS = frozenset(
    {"table", "dashboard", "notebook", "query", "agent", "metric_view", "page"}
)
ALLOWED_STATUSES = frozenset({"certified", "deprecated", "none"})

KIND_MESSAGE = (
    "Choose a table, dashboard, notebook, query, agent, metric view, or page."
)
STATUS_MESSAGE = "Choose certified, deprecated, or none."


class CertError(Exception):
    """Raised when a certification operation violates ontology rules."""


def _require_certify_grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    domain_ids: list[str],
) -> None:
    if has_grant(db, workspace_id, user_id, role, "certify", None):
        return
    for domain_id in domain_ids:
        if has_grant(db, workspace_id, user_id, role, "certify", domain_id):
            return
    raise GrantError(GRANT_MESSAGE)


def _find_certification(
    db: Session, workspace_id: str, kind: str, asset_id: str
) -> OntologyCertification | None:
    return db.execute(
        select(OntologyCertification).where(
            OntologyCertification.workspace_id == workspace_id,
            OntologyCertification.asset_kind == kind,
            OntologyCertification.asset_id == asset_id,
        )
    ).scalar_one_or_none()


def set_certification(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    kind: str,
    asset_id: str,
    status: str,
    domain_ids: list[str],
) -> None:
    if kind not in ALLOWED_KINDS:
        raise CertError(KIND_MESSAGE)
    if status not in ALLOWED_STATUSES:
        raise CertError(STATUS_MESSAGE)

    _require_certify_grant(db, workspace_id, user_id, role, domain_ids)

    existing = _find_certification(db, workspace_id, kind, asset_id)

    if status == "none":
        if existing is not None:
            db.delete(existing)
            db.flush()
        return

    if existing is not None:
        existing.status = status
        db.flush()
        return

    row = OntologyCertification(
        workspace_id=workspace_id,
        asset_kind=kind,
        asset_id=asset_id,
        status=status,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        if row in db:
            db.expunge(row)
        raced = _find_certification(db, workspace_id, kind, asset_id)
        if raced is None:
            raise
        raced.status = status
        db.flush()