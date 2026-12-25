"""Workspace ontology suggestions derived from opens, feedback, and pages."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, load_only

from app.ask.search import tokens
from app.ontology.context.grants import load_principal_grant_context, principal_has_grant
from app.ontology.context.models import (
    OntologyDomain,
    OntologyDomainAsset,
    OntologyFeedback,
    OntologyGrant,
    OntologyPage,
)
from app.ontology.context.search import (
    as_utc,
    build_asset_domain_ids,
    build_pages_by_id,
    domain_scope_ids,
    direct_child_ids_by_parent,
    feedback_row_links,
    window_start,
)
from app.ontology.models.ontology import OntologyAssetOpen, OntologySnippet


def _can_manage_any_domain(
    grants: list[OntologyGrant],
    role: str,
    workspace_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> bool:
    return principal_has_grant(
        grants, role, "manage_domain", None, workspace_id, domains_by_id
    )


def _manageable_domain_ids(
    domains: list[OntologyDomain],
    grants: list[OntologyGrant],
    role: str,
    workspace_id: str,
    domains_by_id: dict[str, OntologyDomain],
) -> list[str]:
    if role == "workspace_admin":
        return [domain.id for domain in domains]
    return [
        domain.id
        for domain in domains
        if principal_has_grant(
            grants, role, "manage_domain", domain.id, workspace_id, domains_by_id
        )
    ]


def _published_page_shares_token(
    snippet_title: str, published_pages: list
) -> bool:
    snippet_tokens = set(tokens(snippet_title))
    if not snippet_tokens:
        return False
    for page in published_pages:
        page_tokens = set(tokens(page.title))
        for synonym in page.synonyms or []:
            page_tokens.update(tokens(synonym))
        if snippet_tokens & page_tokens:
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
    start = window_start(now)

    feedback_rows = account_db.execute(
        select(OntologyFeedback).where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.created_at >= start,
            OntologyFeedback.created_at <= now,
        )
    ).scalars().all()

    domains = account_db.execute(
        select(OntologyDomain).where(OntologyDomain.workspace_id == workspace_id)
    ).scalars().all()
    domain_list = list(domains)
    principal_grants, domains_by_id = load_principal_grant_context(
        account_db, workspace_id, user_id, domain_list
    )
    children_by_parent = direct_child_ids_by_parent(domain_list)

    domain_assets = account_db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == workspace_id
        )
    ).scalars().all()
    linked_asset_keys = {
        (asset.asset_kind, asset.asset_id) for asset in domain_assets
    }

    cited_snippet_ids: set[str] = set()
    cited_asset_keys: set[tuple[str, str]] = set()
    for row in feedback_rows:
        for item in row.cited or []:
            kind = item.get("kind")
            item_id = item.get("id")
            if not kind or not item_id:
                continue
            if kind == "snippet":
                cited_snippet_ids.add(item_id)
            else:
                cited_asset_keys.add((kind, item_id))

    published_pages = list(
        account_db.execute(
            select(OntologyPage)
            .where(
                OntologyPage.workspace_id == workspace_id,
                OntologyPage.status == "published",
            )
            .options(load_only(OntologyPage.title, OntologyPage.synonyms))
        ).scalars().all()
    )
    try:
        from app.catalog.pages.service import workspace_pages

        published_ids = {getattr(page, "id", None) for page in published_pages}
        for page in workspace_pages(account_db, workspace_id):
            if page.status == "published" and page.id not in published_ids:
                published_pages.append(page)
    except Exception:
        pass

    snippet_rows = account_db.execute(
        select(OntologySnippet).options(
            load_only(OntologySnippet.id, OntologySnippet.title)
        )
    ).scalars().all()

    page_link_rows = account_db.execute(
        select(OntologyPage)
        .where(OntologyPage.workspace_id == workspace_id)
        .options(load_only(OntologyPage.id, OntologyPage.domain_id))
    ).scalars().all()
    pages_by_id = build_pages_by_id(list(page_link_rows))
    asset_domain_ids = build_asset_domain_ids(list(domain_assets))

    suggestions: list[dict] = []
    seen: set[tuple[str, ...]] = set()

    def _add(action: str, **payload: str) -> None:
        key = (action, *tuple(sorted(payload.items())))
        if key in seen:
            return
        seen.add(key)
        suggestions.append({"action": action, **payload})

    can_add_to_domain = _can_manage_any_domain(
        principal_grants, role, workspace_id, domains_by_id
    )
    if can_add_to_domain:
        for open_row in account_db.execute(select(OntologyAssetOpen)).scalars():
            opened_at = (
                as_utc(open_row.last_opened_at)
                if open_row.last_opened_at is not None
                else None
            )
            opened_in_window = opened_at is not None and start <= opened_at <= now
            cited_in_window = (open_row.asset_kind, open_row.id) in cited_asset_keys
            if not opened_in_window and not cited_in_window:
                continue
            if (open_row.asset_kind, open_row.id) in linked_asset_keys:
                continue
            _add(
                "add_to_domain",
                asset_kind=open_row.asset_kind,
                asset_id=open_row.id,
            )

    for snippet in snippet_rows:
        if snippet.id not in cited_snippet_ids:
            continue
        if _published_page_shares_token(snippet.title, list(published_pages)):
            continue
        _add("write_page", snippet_id=snippet.id)

    manageable = _manageable_domain_ids(
        domain_list, principal_grants, role, workspace_id, domains_by_id
    )

    for domain_id in manageable:
        scope = domain_scope_ids(domain_id, children_by_parent)
        retrieved = sum(
            1
            for row in feedback_rows
            if feedback_row_links(
                row, scope, pages_by_id, asset_domain_ids, use_cited=False
            )
        )
        if retrieved < 5:
            continue
        cited = sum(
            1
            for row in feedback_rows
            if row.cited
            and feedback_row_links(
                row, scope, pages_by_id, asset_domain_ids, use_cited=True
            )
        )
        if cited / retrieved >= 0.25:
            continue
        _add("review_domain", domain_id=domain_id)

    return suggestions