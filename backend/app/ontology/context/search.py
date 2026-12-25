"""Ontology context search, feedback, domain listing, and health counts."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer, load_only

from app.ask.search import overlap, tokens
from app.ontology.context.grants import (
    build_grant_checker,
    load_principal_grant_context,
    principal_has_grant,
)
from app.ontology.context.models import (
    OntologyCertification,
    OntologyDomain,
    OntologyDomainAsset,
    OntologyFeedback,
    OntologyPage,
)
from app.ontology.context.pages import PageError, visible_page
from app.ontology.models.ontology import OntologySnippet


@dataclass(frozen=True)
class RankPage:
    """Page plus workspace certification status for ranking."""

    page: Any
    certification: str | None = None


@dataclass(frozen=True)
class RankSnippet:
    """Snippet plus workspace certification status for ranking."""

    snippet: OntologySnippet
    certification: str | None = None


_SNIPPET_CAP = 20


def _page_fields(page: Any) -> list[str]:
    synonyms = page.synonyms if page.synonyms is not None else []
    return [page.title, page.description or "", *synonyms]


def _page_band(page: Any, certification: str | None) -> int:
    if certification == "deprecated":
        return 6
    if page.status == "published":
        if certification == "certified":
            return 1
        return 2
    return 3


def _snippet_band(certification: str | None) -> int:
    if certification == "deprecated":
        return 7
    if certification == "certified":
        return 4
    return 5


def _unwrap_page(item: RankPage | Any) -> tuple[Any, str | None]:
    if isinstance(item, RankPage):
        return item.page, item.certification
    return item, None


def _unwrap_snippet(item: RankSnippet | OntologySnippet) -> tuple[OntologySnippet, str | None]:
    if isinstance(item, RankSnippet):
        return item.snippet, item.certification
    return item, None


def rank_context(
    question: str,
    pages: list[RankPage | Any],
    snippets: list[RankSnippet | OntologySnippet],
) -> list[dict[str, Any]]:
    if not tokens(question):
        return []

    scored: list[tuple[int, int, str, dict[str, Any]]] = []

    for item in pages:
        page, certification = _unwrap_page(item)
        score = overlap(question, _page_fields(page))
        if score <= 0:
            continue
        band = _page_band(page, certification)
        scored.append(
            (
                band,
                -score,
                page.title.lower(),
                {"kind": "page", "id": page.id, "title": page.title, "_overlap": score},
            )
        )

    for item in snippets:
        snippet, certification = _unwrap_snippet(item)
        score = overlap(question, [snippet.title, snippet.body])
        if score <= 0:
            continue
        band = _snippet_band(certification)
        scored.append(
            (
                band,
                -score,
                snippet.title.lower(),
                {
                    "kind": "snippet",
                    "id": snippet.id,
                    "title": snippet.title,
                    "_overlap": score,
                },
            )
        )

    scored.sort(key=lambda row: (row[0], row[1], row[2]))

    result: list[dict[str, Any]] = []
    snippets_kept = 0
    for _, _, _, hit in scored:
        if hit["kind"] == "page":
            clean = {k: v for k, v in hit.items() if not k.startswith("_")}
            result.append(clean)
        elif snippets_kept < _SNIPPET_CAP:
            clean = {k: v for k, v in hit.items() if not k.startswith("_")}
            result.append(clean)
            snippets_kept += 1
    return result


def _certification_map(
    db: Session, workspace_id: str
) -> dict[tuple[str, str], str]:
    rows = db.execute(
        select(OntologyCertification).where(
            OntologyCertification.workspace_id == workspace_id
        )
    ).scalars()
    return {(row.asset_kind, row.asset_id): row.status for row in rows}


def search_context(
    account_db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    question: str,
    session_id: str,
    *,
    can: Callable[..., bool],
    visible_catalogs: set[str] | None = None,
    can_edit_page: Callable[[Any], bool] | None = None,
) -> list[dict[str, Any]]:
    certs = _certification_map(account_db, workspace_id)

    domains = list(
        account_db.execute(
            select(OntologyDomain).where(OntologyDomain.workspace_id == workspace_id)
        ).scalars()
    )
    principal_grants, domains_by_id = load_principal_grant_context(
        account_db, workspace_id, user_id, domains
    )
    grant_checker = build_grant_checker(
        principal_grants, role, workspace_id, domains_by_id
    )

    visible_pages: list[RankPage] = []
    seen_page_ids: set[str] = set()
    try:
        from app.catalog.pages.service import page_visible_to, workspace_pages

        for page in workspace_pages(account_db, workspace_id):
            seen_page_ids.add(page.id)
            if visible_catalogs is not None and page.catalog_name not in visible_catalogs:
                continue
            can_browse = bool(
                can(
                    "USE_CATALOG",
                    page.catalog_name,
                    page.schema_name,
                    page.name,
                    "page",
                )
            )
            can_edit = bool(can_edit_page(page)) if can_edit_page is not None else False
            if not page_visible_to(
                page,
                user_id=user_id,
                can_browse=can_browse,
                can_edit=can_edit,
            ):
                continue
            certification = certs.get(("page", page.id))
            visible_pages.append(RankPage(page=page, certification=certification))
    except Exception:
        import logging

        logging.getLogger(__name__).exception("Could not read catalog pages for search")

    page_rows = account_db.execute(
        select(OntologyPage)
        .where(OntologyPage.workspace_id == workspace_id)
        .options(
            load_only(
                OntologyPage.id,
                OntologyPage.workspace_id,
                OntologyPage.domain_id,
                OntologyPage.status,
                OntologyPage.owner_id,
                OntologyPage.title,
                OntologyPage.description,
                OntologyPage.synonyms,
            ),
            defer(OntologyPage.body),
        )
    ).scalars()
    for page in page_rows:
        if page.id in seen_page_ids:
            continue
        try:
            visible_page(
                account_db,
                page,
                user_id=user_id,
                role=role,
                grant_checker=grant_checker,
            )
        except PageError:
            continue
        certification = certs.get(("page", page.id))
        visible_pages.append(RankPage(page=page, certification=certification))

    snippet_query = select(OntologySnippet)
    if visible_catalogs is not None:
        snippet_query = snippet_query.where(
            OntologySnippet.catalog_name.in_(visible_catalogs)
        )
    ranked_snippets: list[RankSnippet] = []
    for snippet in account_db.execute(snippet_query).scalars():
        if not can(
            "USE_CATALOG",
            snippet.catalog_name,
            snippet.schema_name,
            snippet.asset_name,
            snippet.asset_kind,
        ):
            continue
        certification = certs.get((snippet.asset_kind, snippet.id))
        ranked_snippets.append(RankSnippet(snippet=snippet, certification=certification))

    hits = rank_context(question, visible_pages, ranked_snippets)

    retrieved = [{"kind": hit["kind"], "id": hit["id"]} for hit in hits]
    feedback = OntologyFeedback(
        workspace_id=workspace_id,
        session_id=session_id,
        user_id=user_id,
        question=question,
        retrieved=retrieved,
        cited=[],
        useful=None,
    )
    try:
        with account_db.begin_nested():
            account_db.add(feedback)
            account_db.flush()
    except Exception:
        if feedback in account_db:
            account_db.expunge(feedback)
        raise
    return hits


def submit_feedback(
    account_db: Session,
    workspace_id: str,
    user_id: str,
    session_id: str,
    cited: list[dict[str, str]],
    useful: bool | None,
) -> OntologyFeedback:
    row = account_db.execute(
        select(OntologyFeedback)
        .where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.user_id == user_id,
            OntologyFeedback.session_id == session_id,
        )
        .order_by(OntologyFeedback.created_at.desc())
    ).scalars().first()
    if row is None:
        raise ValueError("No feedback row exists for this turn.")
    row.cited = cited
    row.useful = useful
    account_db.flush()
    return row


def list_domains(
    account_db: Session, workspace_id: str, user_id: str, role: str
) -> list[OntologyDomain]:
    domains = list(
        account_db.execute(
            select(OntologyDomain)
            .where(OntologyDomain.workspace_id == workspace_id)
            .order_by(OntologyDomain.name)
        ).scalars()
    )
    principal_grants, domains_by_id = load_principal_grant_context(
        account_db, workspace_id, user_id, domains
    )
    visible: list[OntologyDomain] = []
    for domain in domains:
        if domain.status == "published":
            visible.append(domain)
            continue
        if principal_has_grant(
            principal_grants,
            role,
            "manage_domain",
            domain.id,
            workspace_id,
            domains_by_id,
        ):
            visible.append(domain)
    return visible


def window_start(now: datetime) -> datetime:
    return now - timedelta(days=30)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def direct_child_ids_by_parent(
    domains: list[OntologyDomain],
) -> dict[str | None, set[str]]:
    children: dict[str | None, set[str]] = {}
    for domain in domains:
        children.setdefault(domain.parent_id, set()).add(domain.id)
    return children


def domain_scope_ids(
    domain_id: str, children_by_parent: dict[str | None, set[str]]
) -> set[str]:
    return {domain_id, *children_by_parent.get(domain_id, set())}


def build_pages_by_id(pages: list[OntologyPage]) -> dict[str, str]:
    return {page.id: page.domain_id for page in pages}


def build_asset_domain_ids(
    assets: list[OntologyDomainAsset],
) -> dict[tuple[str, str], set[str]]:
    linked: dict[tuple[str, str], set[str]] = defaultdict(set)
    for asset in assets:
        linked[(asset.asset_kind, asset.asset_id)].add(asset.domain_id)
    return dict(linked)


def load_feedback_linking_maps(
    account_db: Session, workspace_id: str
) -> tuple[dict[str, str], dict[tuple[str, str], set[str]], dict[str | None, set[str]]]:
    domains = account_db.execute(
        select(OntologyDomain).where(OntologyDomain.workspace_id == workspace_id)
    ).scalars().all()
    children_by_parent = direct_child_ids_by_parent(list(domains))
    pages = account_db.execute(
        select(OntologyPage)
        .where(OntologyPage.workspace_id == workspace_id)
        .options(load_only(OntologyPage.id, OntologyPage.domain_id))
    ).scalars().all()
    pages_by_id = build_pages_by_id(list(pages))
    assets = account_db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == workspace_id
        )
    ).scalars().all()
    asset_domain_ids = build_asset_domain_ids(list(assets))
    return pages_by_id, asset_domain_ids, children_by_parent


def feedback_item_links(
    item: dict[str, str],
    domain_scope: set[str],
    pages_by_id: dict[str, str],
    asset_domain_ids: dict[tuple[str, str], set[str]],
) -> bool:
    kind = item.get("kind")
    item_id = item.get("id")
    if not kind or not item_id:
        return False
    if kind == "page":
        page_domain_id = pages_by_id.get(item_id)
        return page_domain_id is not None and page_domain_id in domain_scope
    linked_domains = asset_domain_ids.get((kind, item_id), set())
    return bool(linked_domains & domain_scope)


def feedback_row_links(
    row: OntologyFeedback,
    domain_scope: set[str],
    pages_by_id: dict[str, str],
    asset_domain_ids: dict[tuple[str, str], set[str]],
    *,
    use_cited: bool,
) -> bool:
    items = row.cited if use_cited else row.retrieved
    if not items:
        return False
    return any(
        feedback_item_links(item, domain_scope, pages_by_id, asset_domain_ids)
        for item in items
    )


def health_counts(
    account_db: Session,
    system_db: Session,
    workspace_id: str,
    *,
    domain_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, int]:
    from app.agent_runtime.models import AgentRuntimeSessionDB
    from app.ask.models import AskConversation, AskMessage

    if now is None:
        now = datetime.now(timezone.utc)
    start = window_start(now)

    ask_finished = (
        system_db.execute(
            select(func.count())
            .select_from(AskMessage)
            .join(
                AskConversation,
                AskMessage.conversation_id == AskConversation.id,
            )
            .where(
                AskConversation.workspace_id == workspace_id,
                AskMessage.role == "assistant",
                AskMessage.created_at >= start,
                AskMessage.created_at <= as_utc(now),
            )
        ).scalar()
        or 0
    )

    agent_finished = 0
    for session in system_db.execute(
        select(AgentRuntimeSessionDB).where(
            AgentRuntimeSessionDB.workspace_id == workspace_id,
            AgentRuntimeSessionDB.updated_at >= start,
            AgentRuntimeSessionDB.updated_at <= now,
        )
    ).scalars():
        messages = session.messages or []
        if any(
            isinstance(message, dict) and message.get("role") == "assistant"
            for message in messages
        ):
            agent_finished += 1

    finished_turns = ask_finished + agent_finished

    feedback_rows = account_db.execute(
        select(OntologyFeedback).where(
            OntologyFeedback.workspace_id == workspace_id,
            OntologyFeedback.created_at >= start,
            OntologyFeedback.created_at <= now,
        )
    ).scalars().all()

    if domain_id is None:
        retrieved = len(feedback_rows)
        cited = sum(1 for row in feedback_rows if row.cited)
        return {
            "finished_turns": finished_turns,
            "retrieved": retrieved,
            "cited": cited,
        }

    pages_by_id, asset_domain_ids, children_by_parent = load_feedback_linking_maps(
        account_db, workspace_id
    )
    scope = domain_scope_ids(domain_id, children_by_parent)
    retrieved = sum(
        1
        for row in feedback_rows
        if feedback_row_links(
            row, scope, pages_by_id, asset_domain_ids, use_cited=False
        )
    )
    cited = sum(
        1
        for row in feedback_rows
        if row.cited
        and feedback_row_links(
            row, scope, pages_by_id, asset_domain_ids, use_cited=True
        )
    )
    return {
        "finished_turns": finished_turns,
        "retrieved": retrieved,
        "cited": cited,
    }