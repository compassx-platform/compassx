"""Page draft, publish, and visibility for workspace ontology context."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ontology.context.grants import GrantError, has_grant
from app.ontology.context.models import OntologyDomain, OntologyPage

WORKSPACE_MESSAGE = "Choose a domain in this workspace."
BODY_MESSAGE = "A page body is at most 100000 characters."
SYNONYM_MESSAGE = "A page can have 20 synonyms of 80 characters."
UNAVAILABLE_MESSAGE = "That page is not available."

MAX_BODY_LEN = 100_000
MAX_SYNONYMS = 20
MAX_SYNONYM_LEN = 80


class PageError(Exception):
    """Raised when a page operation violates ontology rules."""


def _validate_body(body: str | None) -> None:
    if body is not None and len(body) > MAX_BODY_LEN:
        raise PageError(BODY_MESSAGE)


def _validate_synonyms(synonyms: list | None) -> None:
    if synonyms is None:
        return
    if len(synonyms) > MAX_SYNONYMS:
        raise PageError(SYNONYM_MESSAGE)
    for synonym in synonyms:
        if len(synonym) > MAX_SYNONYM_LEN:
            raise PageError(SYNONYM_MESSAGE)


def _domain_in_workspace(db: Session, workspace_id: str, domain_id: str) -> OntologyDomain | None:
    domain = db.get(OntologyDomain, domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        return None
    return domain


def _existing_published_by_title(
    db: Session, domain_id: str, title: str
) -> OntologyPage | None:
    lowered = title.lower()
    for page in db.execute(
        select(OntologyPage).where(
            OntologyPage.domain_id == domain_id,
            OntologyPage.status == "published",
        )
    ).scalars():
        if page.title.lower() == lowered:
            return page
    return None


def _require_page_change_grant(
    db: Session, page: OntologyPage, user_id: str, role: str
) -> None:
    workspace_id = page.workspace_id
    domain_id = page.domain_id
    if has_grant(db, workspace_id, user_id, role, "manage_pages", domain_id):
        return
    if has_grant(db, workspace_id, user_id, role, "manage_domain", domain_id):
        return
    raise GrantError("You cannot change this domain.")


def create_page(
    db: Session,
    workspace_id: str,
    *,
    domain_id: str,
    title: str,
    description: str | None,
    body: str | None,
    synonyms: list | None,
    actor: str,
) -> OntologyPage:
    if _domain_in_workspace(db, workspace_id, domain_id) is None:
        raise PageError(WORKSPACE_MESSAGE)
    _validate_body(body)
    _validate_synonyms(synonyms)

    existing = _existing_published_by_title(db, domain_id, title)
    if existing is not None:
        return existing

    page = OntologyPage(
        workspace_id=workspace_id,
        domain_id=domain_id,
        title=title,
        description=description,
        body=body,
        synonyms=synonyms if synonyms is not None else [],
        status="draft",
        owner_id=actor,
        created_by=actor,
        published_at=None,
    )
    db.add(page)
    db.flush()
    return page


def publish_page(
    db: Session, page: OntologyPage, *, user_id: str, role: str
) -> OntologyPage:
    _require_page_change_grant(db, page, user_id, role)
    page.status = "published"
    page.published_at = datetime.now(timezone.utc)
    db.flush()
    return page


def unpublish_page(
    db: Session, page: OntologyPage, *, user_id: str, role: str
) -> OntologyPage:
    _require_page_change_grant(db, page, user_id, role)
    page.status = "draft"
    page.published_at = None
    db.flush()
    return page


def delete_page(db: Session, page: OntologyPage, *, user_id: str, role: str) -> None:
    _require_page_change_grant(db, page, user_id, role)
    db.delete(page)
    db.flush()


def visible_page(
    db: Session,
    page: OntologyPage,
    *,
    user_id: str,
    role: str,
    grant_checker: Callable[[str, str | None], bool] | None = None,
) -> OntologyPage:
    domain = db.get(OntologyDomain, page.domain_id)
    if domain is not None and page.status == "published" and domain.status == "published":
        return page

    workspace_id = page.workspace_id
    domain_id = page.domain_id

    def _has(permission: str, requested_domain_id: str | None) -> bool:
        if grant_checker is not None:
            return grant_checker(permission, requested_domain_id)
        return has_grant(
            db, workspace_id, user_id, role, permission, requested_domain_id
        )

    if _has("manage_pages", domain_id):
        return page
    if _has("manage_domain", domain_id):
        return page

    if (
        domain is not None
        and domain.status == "published"
        and page.status == "draft"
        and page.owner_id == user_id
    ):
        return page

    raise PageError(UNAVAILABLE_MESSAGE)