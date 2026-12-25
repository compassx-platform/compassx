"""Load the assets a person can see, then run one Ask turn and store it."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, defer, load_only

from app.agents.routes._authz import visible_agents
from app.agents.services.agent.orchestrator import orchestrate_stream
from app.agents.services.gateway_llm import connection_from_gateway_model
from app.agents.services.llm_client import chat_stream
from app.ai_gateway.models.provider import AIModelEndpoint
from app.ask.decide import Choice
from app.ask.models import AskAgentSession, AskConversation, AskMessage
from app.ask.search import (
    AssetHit,
    SearchBundle,
    SnippetHit,
    TableContext,
    dashboard_matches,
    first_line,
    rank_ask_snippets,
    rank_hits,
)
from app.ask.sql_guard import statement_error
from app.ask.turn import (
    COULD_NOT_ANSWER,
    NO_WAREHOUSE,
    STOPPED,
    AgentInfo,
    AgentRun,
    SqlBatch,
    StatementResult,
    TurnResult,
    run_turn,
    statement_tables,
)
from app.catalog.models import (
    UnifiedCatalog,
    UnifiedCatalogColumn,
    UnifiedCatalogDashboard,
    UnifiedCatalogNotebook,
    UnifiedCatalogSchema,
    UnifiedCatalogTable,
)
from app.governance.dependencies import Guard
from app.governance.privileges import Privilege
from app.governance.securable import Securable
from app.models.agents import Agent, ChatSession
from app.models.dashboard import Dashboard
from app.ontology.context.grants import build_grant_checker, load_principal_grant_context
from app.ontology.context.models import OntologyCertification, OntologyDomain, OntologyPage
from app.ontology.context.pages import PageError, visible_page
from app.ontology.context.search import RankPage, RankSnippet
from app.ontology.models.ontology import OntologySnippet
from app.ontology.snippets.store import list_snippets, privilege_for, securable_for
from app.sql_warehouse.models import SqlWarehouse
from app.sql_warehouse.query.executor import QueryExecutor

logger = logging.getLogger(__name__)


def _iso(value) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    return None if value is None else str(value)


def message_payload(row: AskMessage) -> dict:
    return {
        "id": row.id,
        "role": row.role,
        "content": row.content or "",
        "kind": row.kind,
        "agent_id": row.agent_id,
        "agent_name": row.agent_name,
        "sql": row.sql,
        "result": row.result,
        "trace": row.trace,
        "created_at": _iso(row.created_at),
    }


def conversation_payload(row: AskConversation, messages: list[AskMessage] | None = None) -> dict:
    body = {
        "id": row.id,
        "title": row.title,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
    }
    if messages is not None:
        body["messages"] = [message_payload(item) for item in messages]
    return body


def _owned(db: Session, guard: Guard, user_id: str, conversation_id: int) -> AskConversation:
    row = (
        db.query(AskConversation)
        .filter(
            AskConversation.id == conversation_id,
            AskConversation.workspace_id == guard.workspace_id,
            AskConversation.user_id == user_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row


def list_conversations(db: Session, guard: Guard, user_id: str) -> list[dict]:
    rows = (
        db.query(AskConversation)
        .filter(AskConversation.workspace_id == guard.workspace_id, AskConversation.user_id == user_id)
        .order_by(AskConversation.updated_at.desc())
        .all()
    )
    return [conversation_payload(row) for row in rows]


def get_conversation(db: Session, guard: Guard, user_id: str, conversation_id: int) -> dict:
    row = _owned(db, guard, user_id, conversation_id)
    messages = (
        db.query(AskMessage)
        .filter(AskMessage.conversation_id == row.id)
        .order_by(AskMessage.created_at.asc(), AskMessage.id.asc())
        .all()
    )
    return conversation_payload(row, messages)


def _certification_map(account_db: Session, workspace_id: str) -> dict[tuple[str, str], str]:
    rows = account_db.execute(
        select(OntologyCertification).where(OntologyCertification.workspace_id == workspace_id)
    ).scalars()
    return {(row.asset_kind, row.asset_id): row.status for row in rows}


def _visible_ask_pages(account_db: Session, guard: Guard) -> tuple[list[RankPage], dict[str, object]]:
    user_id = guard.principal.id
    role = guard.principal.workspace_role(guard.workspace_id) or "analyst"
    domains = list(
        account_db.execute(
            select(OntologyDomain).where(OntologyDomain.workspace_id == guard.workspace_id)
        ).scalars()
    )
    principal_grants, domains_by_id = load_principal_grant_context(
        account_db, guard.workspace_id, user_id, domains
    )
    grant_checker = build_grant_checker(
        principal_grants, role, guard.workspace_id, domains_by_id
    )
    certs = _certification_map(account_db, guard.workspace_id)
    visible_pages: list[RankPage] = []
    pages_by_id: dict[str, object] = {}
    catalog_page_ids: set[str] = set()
    try:
        from app.catalog.pages.service import page_visible_to, workspace_pages

        for page in workspace_pages(account_db, guard.workspace_id):
            catalog_page_ids.add(page.id)
            securable = Securable.page(page.catalog_name, page.schema_name, page.name)
            if not page_visible_to(
                page,
                user_id=user_id,
                can_browse=guard.can(Privilege.BROWSE, securable),
                can_edit=guard.can(Privilege.EDIT, securable) or guard.can(Privilege.MANAGE, securable),
            ):
                continue
            certification = certs.get(("page", page.id))
            visible_pages.append(RankPage(page=page, certification=certification))
            pages_by_id[page.id] = page
    except Exception:
        logger.exception("Ask could not read catalog pages")

    page_rows = account_db.execute(
        select(OntologyPage)
        .where(OntologyPage.workspace_id == guard.workspace_id)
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
        if page.id in catalog_page_ids:
            continue
        visible_pages.append(RankPage(page=page, certification=certification))
        pages_by_id[page.id] = page
    return visible_pages, pages_by_id


def _row_asset_key(row: dict) -> tuple[str, str, str, str] | None:
    kind = row.get("asset_kind")
    full_name = row.get("full_name") or ""
    parts = full_name.split(".")
    if not kind or len(parts) != 3:
        return None
    return (str(kind), parts[0], parts[1], parts[2])


def _snippet_hits(account_db: Session, guard: Guard, question: str) -> list[SnippetHit]:
    def can(privilege, catalog, schema, name, kind):
        try:
            return guard.can(privilege_for(kind), securable_for(kind, catalog, schema, name))
        except Exception:
            return False

    try:
        rows = list_snippets(account_db, None, can)
    except Exception:
        logger.exception("Ask could not read ontology snippets")
        return []

    rows_by_key: dict[tuple[str, str, str, str], dict] = {}
    for row in rows:
        key = _row_asset_key(row)
        if key is not None:
            rows_by_key[key] = row
    wanted_keys = frozenset(rows_by_key)
    snippet_models = (
        [
            snippet
            for snippet in account_db.query(OntologySnippet).all()
            if (snippet.asset_kind, snippet.catalog_name, snippet.schema_name, snippet.asset_name) in wanted_keys
        ]
        if wanted_keys
        else []
    )
    certs = _certification_map(account_db, guard.workspace_id)
    hits_by_snippet_id: dict[str, SnippetHit] = {}
    ranked_snippets: list[RankSnippet] = []
    for snippet in snippet_models:
        row = rows_by_key.get(
            (snippet.asset_kind, snippet.catalog_name, snippet.schema_name, snippet.asset_name)
        )
        if row is None:
            continue
        hit = SnippetHit(
            id=str(row.get("full_name") or row.get("title") or snippet.id),
            title=row.get("title") or "",
            line=first_line(row.get("body") or ""),
        )
        hits_by_snippet_id[snippet.id] = hit
        certification = certs.get((snippet.asset_kind, snippet.id))
        ranked_snippets.append(RankSnippet(snippet=snippet, certification=certification))

    try:
        visible_pages, pages_by_id = _visible_ask_pages(account_db, guard)
    except Exception:
        logger.exception("Ask could not read ontology pages")
        visible_pages, pages_by_id = [], {}

    return rank_ask_snippets(
        question,
        visible_pages,
        ranked_snippets,
        hits_by_snippet_id,
        pages_by_id,
    )


def _dashboards(account_db: Session, guard: Guard) -> list[AssetHit]:
    registrations = {
        row.dashboard_id: row
        for row in account_db.query(UnifiedCatalogDashboard).all()
    }
    hits = []
    for dashboard in account_db.query(Dashboard).all():
        registration = registrations.get(dashboard.id)
        if registration is None:
            continue
        securable = Securable.dashboard(registration.catalog_name, registration.schema_name, registration.name)
        if not guard.can(Privilege.BROWSE, securable):
            continue
        names = []
        for dataset in dashboard.datasets or []:
            if isinstance(dataset, dict) and dataset.get("name"):
                names.append(str(dataset["name"]))
        hits.append(AssetHit(id=str(dashboard.id), name=dashboard.name or "", detail=" ".join(names)))
    return hits


def _matched_dashboards(question: str, hits: list[AssetHit], snippets: list[SnippetHit]) -> tuple[list[AssetHit], int]:
    matched = [hit for hit in hits if dashboard_matches(question, hit, snippets)]
    matched.sort(key=lambda hit: hit.name.lower())
    return matched[:15], len(matched)


def _agents(system_db: Session, guard: Guard) -> list[AssetHit]:
    rows = (
        system_db.query(Agent)
        .filter(Agent.workspace_id == guard.workspace_id, Agent.is_active.is_(True))
        .all()
    )
    visible = visible_agents(guard, rows)
    return [AssetHit(id=str(agent.id), name=agent.name or "", detail=agent.description or "") for agent in visible]


def _tables(account_db: Session, guard: Guard, question: str) -> tuple[list[TableContext], list[TableContext]]:
    rows = (
        account_db.query(UnifiedCatalogTable, UnifiedCatalogSchema, UnifiedCatalog)
        .join(UnifiedCatalogSchema, UnifiedCatalogTable.schema_id == UnifiedCatalogSchema.id)
        .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
        .all()
    )
    contexts: list[TableContext] = []
    for table, schema, catalog in rows:
        try:
            allowed = guard.can(Privilege.BROWSE, Securable.table(catalog.name, schema.name, table.name))
        except Exception:
            allowed = False
        if not allowed:
            continue
        full_name = f"{catalog.name}.{schema.name}.{table.name}"
        contexts.append(TableContext(full_name=full_name, comment=table.description or ""))
    ranked = [item for item in contexts if dashboard_matches(question, AssetHit(item.full_name, item.full_name, item.comment), [])]
    ranked.sort(key=lambda item: item.full_name.lower())
    chosen = ranked[:40]
    if chosen:
        ids = []
        by_name = {}
        id_rows = (
            account_db.query(UnifiedCatalogTable.id, UnifiedCatalog.name, UnifiedCatalogSchema.name, UnifiedCatalogTable.name)
            .join(UnifiedCatalogSchema, UnifiedCatalogTable.schema_id == UnifiedCatalogSchema.id)
            .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
            .all()
        )
        wanted = {item.full_name for item in chosen}
        for table_id, catalog_name, schema_name, table_name in id_rows:
            full_name = f"{catalog_name}.{schema_name}.{table_name}"
            if full_name in wanted:
                ids.append(table_id)
                by_name[table_id] = full_name
        grouped: dict[str, list[dict]] = {item.full_name: [] for item in chosen}
        if ids:
            columns = (
                account_db.query(UnifiedCatalogColumn)
                .filter(UnifiedCatalogColumn.table_id.in_(ids))
                .order_by(UnifiedCatalogColumn.ordinal.asc())
                .all()
            )
            for column in columns:
                full_name = by_name.get(column.table_id)
                if full_name and len(grouped[full_name]) < 12:
                    grouped[full_name].append(
                        {"name": column.name, "type": column.data_type, "comment": column.description or ""}
                    )
        for item in chosen:
            item.columns = grouped.get(item.full_name, [])
    return ranked, chosen


def _notebooks(account_db: Session, guard: Guard) -> list[AssetHit]:
    hits = []
    for notebook in account_db.query(UnifiedCatalogNotebook).all():
        try:
            allowed = guard.can(
                Privilege.BROWSE,
                Securable.notebook(notebook.catalog_name, notebook.schema_name, notebook.name),
            )
        except Exception:
            allowed = False
        if allowed:
            hits.append(AssetHit(id=str(notebook.id), name=notebook.name or "", detail=notebook.comment or ""))
    return hits


def collect_search(account_db: Session, system_db: Session, guard: Guard, question: str) -> SearchBundle:
    snippets = _snippet_hits(account_db, guard, question)
    dashboards, dash_count = _matched_dashboards(question, _dashboards(account_db, guard), snippets)
    agents, agent_count = rank_hits(question, _agents(system_db, guard), 15)
    ranked_tables, query_tables = _tables(account_db, guard, question)
    notebooks, note_count = rank_hits(question, _notebooks(account_db, guard), 15)
    return SearchBundle(
        dashboards=dashboards,
        agents=agents,
        tables=[AssetHit(item.full_name, item.full_name, item.comment) for item in ranked_tables[:15]],
        notebooks=notebooks,
        snippets=snippets,
        counts={
            "dashboards": dash_count,
            "agents": agent_count,
            "tables": len(ranked_tables),
            "notebooks": note_count,
            "snippets": len(snippets),
        },
        query_tables=query_tables,
    )


def _default_model(account_db: Session, workspace_id: str) -> str | None:
    row = (
        account_db.query(AIModelEndpoint)
        .filter(
            AIModelEndpoint.workspace_id == workspace_id,
            AIModelEndpoint.is_default.is_(True),
            AIModelEndpoint.is_active.is_(True),
        )
        .first()
    )
    return row.name if row is not None else None


async def _complete(workspace_id: str, model_name: str | None, system: str, user: str) -> str:
    if not model_name:
        return ""
    conn = connection_from_gateway_model(model_name, workspace_id)
    if conn is None:
        return ""
    parts: list[str] = []
    try:
        async for event in chat_stream(conn, [{"role": "user", "content": user}], system_prompt=system, workspace_id=workspace_id):
            if event.get("type") == "text":
                parts.append(event.get("delta") or "")
    except Exception:
        logger.exception("Ask model call failed")
        return ""
    return "".join(parts).strip()


def _parse_writer(text: str) -> tuple[list[str], str]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return [], ""
    statements = payload.get("statements") if isinstance(payload, dict) else None
    sentence = payload.get("sentence") if isinstance(payload, dict) else ""
    if not isinstance(statements, list):
        return [], ""
    return [str(item) for item in statements if str(item).strip()], str(sentence or "")


def _history(messages: list[AskMessage]) -> str:
    lines = []
    for row in messages[-12:]:
        text = (row.content or "")[:2000]
        lines.append(f"{row.role}: {text}")
    return "\n".join(lines)


def _dataset_sql(account_db: Session, dashboard_id: str) -> list[str]:
    dashboard = account_db.query(Dashboard).filter(Dashboard.id == dashboard_id).first()
    if dashboard is None:
        return []
    found = []
    for dataset in dashboard.datasets or []:
        if not isinstance(dataset, dict):
            continue
        sql = str(dataset.get("sql") or dataset.get("query") or "").strip()
        if sql and statement_error(sql) is None:
            found.append(sql)
        if len(found) == 6:
            break
    return found


def _rows(columns: list, rows: list) -> list[list]:
    normalized = []
    for row in rows or []:
        if isinstance(row, dict):
            normalized.append([row.get(column) for column in columns])
        elif isinstance(row, (list, tuple)):
            normalized.append(list(row))
        else:
            normalized.append([row])
    return normalized


async def send_message(
    *,
    system_db: Session,
    account_db: Session,
    guard: Guard,
    user_id: str,
    content: str,
    conversation_id: int | None,
    choice_id: str | None,
    conversation_key: str | None = None,
) -> dict:
    text = (content or "").strip()
    if not text and not choice_id:
        raise HTTPException(status_code=400, detail="A question is required")
    if conversation_id is None and conversation_key:
        existing = (
            system_db.query(AskConversation)
            .filter(
                AskConversation.workspace_id == guard.workspace_id,
                AskConversation.user_id == user_id,
                AskConversation.title == conversation_key,
            )
            .order_by(AskConversation.id.desc())
            .first()
        )
        if existing is not None:
            conversation_id = existing.id
    if conversation_id is None:
        conversation = AskConversation(
            workspace_id=guard.workspace_id,
            user_id=user_id,
            title=conversation_key or text[:80] or "Ask",
        )
        system_db.add(conversation)
        system_db.commit()
        system_db.refresh(conversation)
    else:
        conversation = _owned(system_db, guard, user_id, conversation_id)

    prior = (
        system_db.query(AskMessage)
        .filter(AskMessage.conversation_id == conversation.id)
        .order_by(AskMessage.created_at.asc(), AskMessage.id.asc())
        .all()
    )
    system_db.add(AskMessage(conversation_id=conversation.id, role="user", content=text or choice_id))
    system_db.commit()

    bundle = collect_search(account_db, system_db, guard, text)
    forced = _forced_choice(prior, choice_id, text)
    model_name = _default_model(account_db, guard.workspace_id)
    history = _history(prior)

    links = {
        str(link.agent_id): link.chat_session_id
        for link in system_db.query(AskAgentSession).filter(AskAgentSession.conversation_id == conversation.id).all()
    }
    allowed_agents = {hit.id for hit in _agents(system_db, guard)}
    allowed_dashboards = {hit.id for hit in _dashboards(account_db, guard)}

    def can_browse(kind: str, asset_id: str) -> bool:
        if kind == "agent":
            return asset_id in allowed_agents
        if kind == "dashboard":
            return asset_id in allowed_dashboards
        return False

    def info(agent_id: str) -> AgentInfo | None:
        agent = (
            system_db.query(Agent)
            .filter(Agent.id == int(agent_id), Agent.workspace_id == guard.workspace_id)
            .first()
        )
        if agent is None:
            return None
        return AgentInfo(
            name=agent.name or "Agent",
            paused=(agent.status or "").lower() == "paused",
            has_model=bool(agent.model and str(agent.model).strip()),
        )

    async def agent_runner(agent_id: str, question: str, session_id: int | None) -> AgentRun:
        if session_id is None:
            chat = ChatSession(workspace_id=guard.workspace_id, agent_id=int(agent_id), title=(question or "Ask")[:80])
            system_db.add(chat)
            system_db.flush()
            system_db.add(
                AskAgentSession(conversation_id=conversation.id, agent_id=int(agent_id), chat_session_id=chat.id)
            )
            system_db.commit()
            session_id = chat.id
        chunks: list[str] = []
        error = ""
        try:
            async for event in orchestrate_stream(
                session_id,
                question,
                system_db,
                user_id=user_id,
                workspace_id=guard.workspace_id,
            ):
                if event.get("type") == "text":
                    chunks.append(event.get("delta") or "")
                elif event.get("type") == "error":
                    error = event.get("message") or "The agent failed."
        except Exception as exc:
            logger.exception("Ask agent call failed")
            error = str(exc)
        body = "".join(chunks).strip()
        if error and not body:
            return AgentRun(ok=False, text="", session_id=session_id, error=error)
        if not body:
            return AgentRun(ok=False, text="", session_id=session_id, error="")
        return AgentRun(ok=True, text=body, session_id=session_id)

    def dashboard_sql(dashboard_id: str) -> list[str]:
        return _dataset_sql(account_db, dashboard_id)

    def dashboard_name(dashboard_id: str) -> str:
        row = account_db.query(Dashboard).filter(Dashboard.id == dashboard_id).first()
        return row.name if row is not None else ""

    async def sql_runner(statements: list[str]) -> SqlBatch:
        warehouse = (
            system_db.query(SqlWarehouse)
            .filter(SqlWarehouse.workspace_id == guard.workspace_id, SqlWarehouse.is_default.is_(True))
            .first()
        )
        if warehouse is None:
            return SqlBatch(ok=False, retryable=False, message=NO_WAREHOUSE)
        if warehouse.status != "running":
            return SqlBatch(ok=False, retryable=False, message=STOPPED)
        ran: list[StatementResult] = []
        for sql in statements:
            try:
                from app.database import AccountSessionLocal
                from app.sql_warehouse.metric_auth import executor_metric_kwargs

                account_db = AccountSessionLocal()
                try:
                    payload = await QueryExecutor(system_db, system_db).run(
                        warehouse=warehouse,
                        sql=sql,
                        user_id=user_id,
                        max_rows=200,
                        source="ask",
                        **executor_metric_kwargs(
                            account_db, system_db, user_id, guard.workspace_id
                        ),
                    )
                finally:
                    account_db.close()
            except Exception as exc:
                logger.exception("Ask query failed")
                return SqlBatch(ok=False, retryable=True, message=str(exc), statements=ran)
            columns = [str(column) for column in payload.get("columns") or []]
            ran.append(
                StatementResult(sql=sql, tables=statement_tables(sql), columns=columns, rows=_rows(columns, payload.get("rows") or []))
            )
        return SqlBatch(ok=True, retryable=False, message="", statements=ran)

    async def writer(error: str | None) -> tuple[list[str], str]:
        table_lines = []
        for table in bundle.query_tables:
            columns = ", ".join(
                f"{column['name']} {column['type']}" for column in table.columns[:12]
            )
            table_lines.append(f"{table.full_name}: {table.comment} Columns: {columns}")
        prompt = (
            "Write at most 6 read-only SELECT statements and one business sentence. "
            "Return JSON {\"statements\": [\"SELECT ...\"], \"sentence\": \"...\"}. "
            "Use only the tables listed. Do not invent a measure when a listed column already has it.\n\n"
            f"Question:\n{text}\n\nHistory:\n{history}\n\nTables:\n" + "\n".join(table_lines)
        )
        if error:
            prompt += f"\n\nThe previous statement failed: {error}"
        raw = await _complete(guard.workspace_id, model_name, "You write read-only SQL for a business question.", prompt)
        return _parse_writer(raw)

    async def narrator(columns: list[str], rows: list[list], path: str) -> str:
        preview = rows[:20]
        raw = await _complete(
            guard.workspace_id,
            model_name,
            "Answer in everyday business language. Do not lead with SQL.",
            f"Question: {text}\nColumns: {columns}\nRows: {preview}\nSnippets: {[hit.line for hit in bundle.snippets[:8]]}\nEnd with: {path}",
        )
        if raw:
            return raw
        return f"{len(rows)} rows. {path}"

    try:
        result: TurnResult = await run_turn(
            question=text,
            bundle=bundle,
            sessions=links,
            choice=forced,
            can_browse=can_browse,
            agent_info=info,
            agent_runner=agent_runner,
            dashboard_sql=dashboard_sql,
            dashboard_name=dashboard_name,
            sql_runner=sql_runner,
            writer=writer,
            narrator=narrator,
        )
    except Exception:
        logger.exception("Ask turn failed")
        result = TurnResult(kind="error", content=COULD_NOT_ANSWER, trace={})

    system_db.add(
        AskMessage(
            conversation_id=conversation.id,
            role="assistant",
            content=result.content,
            kind=result.kind,
            agent_id=result.agent_id,
            agent_name=result.agent_name,
            child_session_id=result.child_session_id,
            sql=result.sql,
            result=result.result,
            trace=result.trace,
        )
    )
    conversation.updated_at = datetime.now(timezone.utc)
    system_db.commit()
    return get_conversation(system_db, guard, user_id, conversation.id)


def _forced_choice(prior: list[AskMessage], choice_id: str | None, text: str) -> Choice | None:
    if not choice_id:
        return None
    for row in reversed(prior):
        if row.role != "assistant" or row.kind != "clarify":
            continue
        for option in (row.trace or {}).get("options") or []:
            if str(option.get("id")) == str(choice_id):
                if option.get("kind") == "agent":
                    return Choice(
                        action="ask_agent",
                        agent_id=str(option["id"]),
                        dashboard_id=option.get("dashboard_id"),
                        question=text,
                        sentence=f"You chose {option.get('name')}.",
                    )
                return Choice(
                    action="use_dashboard",
                    dashboard_id=str(option["id"]),
                    sentence=f"You chose {option.get('name')}.",
                )
        break
    return None
