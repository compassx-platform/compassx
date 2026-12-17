"""Ontology context search, feedback, domain listing, and health counts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ask.search import overlap, tokens
from app.ontology.context.grants import has_grant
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

    page: OntologyPage
    certification: str | None = None


@dataclass(frozen=True)
class RankSnippet:
    """Snippet plus workspace certification status for ranking."""

    snippet: OntologySnippet
    certification: str | None = None


_SNIPPET_CAP = 20


def _page_fields(page: OntologyPage) -> list[str]:
    synonyms = page.synonyms if page.synonyms is not None else []
    return [page.title, page.description or "", *synonyms]


def _page_band(page: OntologyPage, certification: str | None) -> int:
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


def _unwrap_page(item: RankPage | OntologyPage) -> tuple[OntologyPage, str | None]:
    if isinstance(item, RankPage):
        return item.page, item.certification
    return item, None


def _unwrap_snippet(item: RankSnippet | OntologySnippet) -> tuple[OntologySnippet, str | None]:
    if isinstance(item, RankSnippet):
        return item.snippet, item.certification
    return item, None


def rank_context(
    question: str,
    pages: list[RankPage | OntologyPage],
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
) -> list[dict[str, Any]]:
    certs = _certification_map(account_db, workspace_id)

    visible_pages: list[RankPage] = []
    for page in account_db.execute(
        select(OntologyPage).where(OntologyPage.workspace_id == workspace_id)
    ).scalars():
        try:
            visible_page(account_db, page, user_id=user_id, role=role)
        except PageError:
            continue
        certification = certs.get(("page", page.id))
        visible_pages.append(RankPage(page=page, certification=certification))

    ranked_snippets: list[RankSnippet] = []
    for snippet in account_db.execute(select(OntologySnippet)).scalars():
        if visible_catalogs is not None and snippet.catalog_name not in visible_catalogs:
            continue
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
    account_db.add(
        OntologyFeedback(
            workspace_id=workspace_id,
            session_id=session_id,
            user_id=user_id,
            question=question,
            retrieved=retrieved,
            cited=[],
            useful=None,
        )
    )
    account_db.flush()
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
    domains = account_db.execute(
        select(OntologyDomain)
        .where(OntologyDomain.workspace_id == workspace_id)
        .order_by(OntologyDomain.name)
    ).scalars().all()
    visible: list[OntologyDomain] = []
    for domain in domains:
        if domain.status == "published":
            visible.append(domain)
            continue
        if has_grant(
            account_db, workspace_id, user_id, role, "manage_domain", domain.id
        ):
            visible.append(domain)
    return visible


def _window_start(now: datetime) -> datetime:
    return now - timedelta(days=30)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _direct_child_domain_ids(
    account_db: Session, workspace_id: str, domain_id: str
) -> set[str]:
    return {
        row.id
        for row in account_db.execute(
            select(OntologyDomain).where(
                OntologyDomain.workspace_id == workspace_id,
                OntologyDomain.parent_id == domain_id,
            )
        ).scalars()
    }


def _domain_scope(
    account_db: Session, workspace_id: str, domain_id: str
) -> set[str]:
    return {domain_id, *_direct_child_domain_ids(account_db, workspace_id, domain_id)}


def _feedback_item_links_domain(
    account_db: Session,
    workspace_id: str,
    domain_scope: set[str],
    item: dict[str, str],
) -> bool:
    kind = item.get("kind")
    item_id = item.get("id")
    if not kind or not item_id:
        return False
    if kind == "page":
        page = account_db.get(OntologyPage, item_id)
        return page is not None and page.domain_id in domain_scope
    asset = account_db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.asset_kind == kind,
            OntologyDomainAsset.asset_id == item_id,
        )
    ).scalar_one_or_none()
    return asset is not None and asset.domain_id in domain_scope


def _feedback_row_links_domain(
    account_db: Session,
    workspace_id: str,
    domain_id: str,
    row: OntologyFeedback,
    *,
    use_cited: bool,
) -> bool:
    domain_scope = _domain_scope(account_db, workspace_id, domain_id)
    items = row.cited if use_cited else row.retrieved
    if not items:
        return False
    return any(
        _feedback_item_links_domain(account_db, workspace_id, domain_scope, item)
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
    window_start = _window_start(now)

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
                AskMessage.created_at >= window_start,
                AskMessage.created_at <= _as_utc(now),
            )
        ).scalar()
        or 0
    )

    agent_finished = 0
    for session in system_db.execute(
        select(AgentRuntimeSessionDB).where(
            AgentRuntimeSessionDB.workspace_id == workspace_id,
        )
    ).scalars():
        updated_at = _as_utc(session.updated_at) if session.updated_at else None
        if updated_at is None or updated_at < window_start or updated_at > now:
            continue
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
            OntologyFeedback.created_at >= window_start,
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

    retrieved = sum(
        1
        for row in feedback_rows
        if _feedback_row_links_domain(
            account_db, workspace_id, domain_id, row, use_cited=False
        )
    )
    cited = sum(
        1
        for row in feedback_rows
        if row.cited
        and _feedback_row_links_domain(
            account_db, workspace_id, domain_id, row, use_cited=True
        )
    )
    return {
        "finished_turns": finished_turns,
        "retrieved": retrieved,
        "cited": cited,
    }