"""Workspace ontology suggestions derived from opens, feedback, and pages."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ask.search import tokens
from app.ontology.context.grants import has_grant
from app.ontology.context.models import (
    OntologyDomain,
    OntologyDomainAsset,
    OntologyFeedback,
    OntologyPage,
)
from app.ontology.context.search import (
    _as_utc,
    _feedback_row_links_domain,
    _window_start,
)
from app.ontology.models.ontology import OntologyAssetOpen, OntologySnippet


def _can_manage_any_domain(
    db: Session, workspace_id: str, user_id: str, role: str
) -> bool:
    if role == "workspace_admin":
        return True
    return has_grant(db, workspace_id, user_id, role, "manage_domain", None)


def _manageable_domain_ids(
    db: Session, workspace_id: str, user_id: str, role: str
) -> list[str]:
    if role == "workspace_admin":
        return [
            row.id
            for row in db.execute(
                select(OntologyDomain).where(
                    OntologyDomain.workspace_id == workspace_id
                )
            ).scalars()
        ]
    domains = db.execute(
        select(OntologyDomain).where(OntologyDomain.workspace_id == workspace_id)
    ).scalars()
    return [
        domain.id
        for domain in domains
        if has_grant(
            db, workspace_id, user_id, role, "manage_domain", domain.id
        )
    ]


def _domain_asset_exists(
    db: Session, workspace_id: str, asset_kind: str, asset_id: str
) -> bool:
    row = db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.asset_kind == asset_kind,
            OntologyDomainAsset.asset_id == asset_id,
        )
    ).first()
    return row is not None


def _published_page_shares_token(
    db: Session, workspace_id: str, snippet_title: str
) -> bool:
    snippet_tokens = set(tokens(snippet_title))
    if not snippet_tokens:
        return False
    for page in db.execute(
        select(OntologyPage).where(
            OntologyPage.workspace_id == workspace_id,
            OntologyPage.status == "published",
        )
    ).scalars():
        page_tokens = set(tokens(page.title))
        for synonym in page.synonyms or []:
            page_tokens.update(tokens(synonym))
        if snippet_tokens & page_tokens:
            return True
    return False


def _snippet_cited_in_window(
    db: Session,
    workspace_id: str,
    snippet_id: str,
    window_start: datetime,
    now: datetime,
) -> bool:
    for row in db.execute(
        select(OntologyFeedback).where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.created_at >= window_start,
            OntologyFeedback.created_at <= now,
        )
    ).scalars():
        for item in row.cited or []:
            if item.get("kind") == "snippet" and item.get("id") == snippet_id:
                return True
    return False


def _open_signals_in_window(
    db: Session,
    workspace_id: str,
    asset_kind: str,
    asset_id: str,
    window_start: datetime,
    now: datetime,
) -> bool:
    for row in db.execute(
        select(OntologyFeedback).where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.created_at >= window_start,
            OntologyFeedback.created_at <= now,
        )
    ).scalars():
        for item in row.cited or []:
            if item.get("kind") == asset_kind and item.get("id") == asset_id:
                return True
    return False


def suggestions_for(
    account_db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    *,
    now: datetime | None = None,
) -> list[dict]:
    if now is None:
        now = datetime.now(timezone.utc)
    window_start = _window_start(now)

    suggestions: list[dict] = []
    seen: set[tuple[str, ...]] = set()

    def _add(action: str, **payload: str) -> None:
        key = (action, *tuple(sorted(payload.items())))
        if key in seen:
            return
        seen.add(key)
        suggestions.append({"action": action, **payload})

    can_add_to_domain = _can_manage_any_domain(
        account_db, workspace_id, user_id, role
    )
    if can_add_to_domain:
        for open_row in account_db.execute(select(OntologyAssetOpen)).scalars():
            opened_at = (
                _as_utc(open_row.last_opened_at)
                if open_row.last_opened_at is not None
                else None
            )
            opened_in_window = (
                opened_at is not None and window_start <= opened_at <= now
            )
            cited_in_window = _open_signals_in_window(
                account_db,
                workspace_id,
                open_row.asset_kind,
                open_row.id,
                window_start,
                now,
            )
            if not opened_in_window and not cited_in_window:
                continue
            if _domain_asset_exists(
                account_db,
                workspace_id,
                open_row.asset_kind,
                open_row.id,
            ):
                continue
            _add(
                "add_to_domain",
                asset_kind=open_row.asset_kind,
                asset_id=open_row.id,
            )

    for snippet in account_db.execute(select(OntologySnippet)).scalars():
        if not _snippet_cited_in_window(
            account_db, workspace_id, snippet.id, window_start, now
        ):
            continue
        if _published_page_shares_token(account_db, workspace_id, snippet.title):
            continue
        _add("write_page", snippet_id=snippet.id)

    manageable = _manageable_domain_ids(
        account_db, workspace_id, user_id, role
    )

    feedback_rows = account_db.execute(
        select(OntologyFeedback).where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.created_at >= window_start,
            OntologyFeedback.created_at <= now,
        )
    ).scalars().all()

    for domain_id in manageable:
        retrieved = sum(
            1
            for row in feedback_rows
            if _feedback_row_links_domain(
                account_db, workspace_id, domain_id, row, use_cited=False
            )
        )
        if retrieved < 5:
            continue
        cited = sum(
            1
            for row in feedback_rows
            if row.cited
            and _feedback_row_links_domain(
                account_db, workspace_id, domain_id, row, use_cited=True
            )
        )
        if cited / retrieved >= 0.25:
            continue
        _add("review_domain", domain_id=domain_id)

    return suggestions