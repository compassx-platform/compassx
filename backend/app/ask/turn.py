"""Run one Ask turn: search results in, one stored result out."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

from app.ask.decide import Choice, decide
from app.ask.search import SearchBundle
from app.ask.sql_guard import accept_statements, table_names

ACCESS = "You don't have access to that source."
COULD_NOT_ANSWER = "Ask could not answer from the data."
NO_ROWS = "The window had no rows."
NO_WAREHOUSE = "No SQL warehouse is set as the default."
STOPPED = "The SQL warehouse is stopped."
_KEPT_ERRORS = {NO_WAREHOUSE, STOPPED}


@dataclass
class AgentInfo:
    name: str
    paused: bool
    has_model: bool


@dataclass
class AgentRun:
    ok: bool
    text: str
    session_id: int | None
    error: str = ""


@dataclass
class StatementResult:
    sql: str
    tables: list[str]
    columns: list[str]
    rows: list[list]


@dataclass
class SqlBatch:
    ok: bool
    retryable: bool
    message: str
    statements: list[StatementResult] = field(default_factory=list)


@dataclass
class TurnResult:
    kind: str
    content: str
    agent_id: str | None = None
    agent_name: str | None = None
    child_session_id: int | None = None
    sql: str | None = None
    result: dict | None = None
    trace: dict = field(default_factory=dict)


AgentRunner = Callable[[str, str, int | None], Awaitable[AgentRun]]
SqlRunner = Callable[[list[str]], Awaitable[SqlBatch]]
Writer = Callable[[str | None], Awaitable[tuple[list[str], str]]]
Narrator = Callable[[list[str], list[list], str], Awaitable[str]]


def chart_kind(columns: list[str], rows: list[list]) -> str:
    if len(columns) != 2 or len(rows) < 2:
        return ""
    flags = [_column_kind(columns[index], [row[index] for row in rows if len(row) > index]) for index in (0, 1)]
    if sorted(flags) == ["number", "time"]:
        return "line"
    return ""


def _column_kind(name: str, values: list) -> str:
    label = (name or "").lower()
    if any(part in label for part in ("date", "day", "time", "ts")):
        return "time"
    sample = next((value for value in values if value not in (None, "")), None)
    if isinstance(sample, str) and len(sample) >= 10 and sample[4:5] == "-" and sample[7:8] == "-":
        return "time"
    if sample is not None and _is_number(sample) and not any(part in label for part in ("date", "day", "time", "ts")):
        return "number"
    return "other"


def _is_number(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if isinstance(value, str):
        try:
            float(value)
            return True
        except ValueError:
            return False
    return False


def _trace(bundle: SearchBundle, choice: Choice, *, asked: dict | None, fallback: str | None, statements: list[dict], chart: str) -> dict:
    def names(hits):
        return [{"id": hit.id, "name": hit.name} for hit in hits]

    return {
        "search": {
            "dashboards": names(bundle.dashboards),
            "agents": names(bundle.agents),
            "tables": names(bundle.tables),
            "notebooks": names(bundle.notebooks),
            "counts": bundle.counts,
        },
        "snippets": [{"id": hit.id, "text": hit.line} for hit in bundle.snippets],
        "choice": choice.sentence,
        "asked": asked,
        "fallback": fallback,
        "statements": statements,
        "chart": chart,
        "options": choice.options,
    }


def _path_sentence(agent_name: str | None, dashboard_name: str | None, fallback: str | None) -> str:
    if agent_name and not fallback:
        return f"Asked {agent_name}."
    if dashboard_name and fallback:
        return f"Ran the {dashboard_name} dataset because {agent_name or 'the agent'} could not answer."
    if dashboard_name:
        return f"Ran the {dashboard_name} dataset."
    return "Ran a warehouse query."


async def run_turn(
    *,
    question: str,
    bundle: SearchBundle,
    sessions: dict[str, int],
    choice: Choice | None,
    can_browse,
    agent_info: Callable[[str], AgentInfo | None],
    agent_runner: AgentRunner,
    dashboard_sql: Callable[[str], list[str]],
    dashboard_name: Callable[[str], str],
    sql_runner: SqlRunner,
    writer: Writer,
    narrator: Narrator,
) -> TurnResult:
    selected = choice or decide(question, bundle)
    if selected.action == "clarify":
        return TurnResult(kind="clarify", content=selected.prompt, trace=_trace(bundle, selected, asked=None, fallback=None, statements=[], chart=""))
    if selected.action == "ask_agent":
        return await _ask_agent(
            question=selected.question or question,
            bundle=bundle,
            choice=selected,
            sessions=sessions,
            can_browse=can_browse,
            agent_info=agent_info,
            agent_runner=agent_runner,
            dashboard_sql=dashboard_sql,
            dashboard_name=dashboard_name,
            sql_runner=sql_runner,
            writer=writer,
            narrator=narrator,
        )
    if selected.action == "use_dashboard":
        if not selected.dashboard_id or not can_browse("dashboard", selected.dashboard_id):
            return _access(bundle, selected)
        return await _run_dashboard(
            bundle=bundle,
            choice=selected,
            asked=None,
            fallback=None,
            dashboard_sql=dashboard_sql,
            dashboard_name=dashboard_name,
            sql_runner=sql_runner,
            narrator=narrator,
            agent_name=None,
        )
    return await _run_direct(
        bundle=bundle,
        choice=selected,
        asked=None,
        fallback=None,
        sql_runner=sql_runner,
        writer=writer,
        narrator=narrator,
        agent_name=None,
        dashboard_name_text=None,
    )


async def _ask_agent(*, question, bundle, choice, sessions, can_browse, agent_info, agent_runner, dashboard_sql, dashboard_name, sql_runner, writer, narrator) -> TurnResult:
    agent_id = choice.agent_id or ""
    if not agent_id or not can_browse("agent", agent_id):
        return _access(bundle, choice)
    info = agent_info(agent_id)
    if info is None:
        return _access(bundle, choice)
    asked = {"agent_id": agent_id, "agent_name": info.name, "question": question}
    fallback = None
    if info.paused:
        fallback = f"{info.name} is paused."
    elif not info.has_model:
        fallback = f"{info.name} has no model configured."
    else:
        run = await agent_runner(agent_id, question, sessions.get(agent_id))
        if run.session_id is not None:
            sessions[agent_id] = run.session_id
        if run.ok and run.text.strip():
            return TurnResult(
                kind="agent",
                content=run.text,
                agent_id=agent_id,
                agent_name=info.name,
                child_session_id=run.session_id,
                trace=_trace(bundle, choice, asked=asked, fallback=None, statements=[], chart=""),
            )
        fallback = run.error.strip() or f"{info.name} finished without an answer."
    if choice.dashboard_id and can_browse("dashboard", choice.dashboard_id):
        return await _run_dashboard(
            bundle=bundle,
            choice=choice,
            asked=asked,
            fallback=fallback,
            dashboard_sql=dashboard_sql,
            dashboard_name=dashboard_name,
            sql_runner=sql_runner,
            narrator=narrator,
            agent_name=info.name,
        )
    return await _run_direct(
        bundle=bundle,
        choice=choice,
        asked=asked,
        fallback=fallback,
        sql_runner=sql_runner,
        writer=writer,
        narrator=narrator,
        agent_name=info.name,
        dashboard_name_text=None,
    )


async def _run_dashboard(*, bundle, choice, asked, fallback, dashboard_sql, dashboard_name, sql_runner, narrator, agent_name) -> TurnResult:
    name = dashboard_name(choice.dashboard_id) or "dashboard"
    statements = [sql for sql in dashboard_sql(choice.dashboard_id) if (sql or "").strip()][:6]
    if not statements:
        return _query_failure(bundle, choice, asked, fallback, COULD_NOT_ANSWER)
    batch = await sql_runner(statements)
    if not batch.ok:
        message = batch.message if batch.message in _KEPT_ERRORS else COULD_NOT_ANSWER
        return _query_failure(bundle, choice, asked, fallback, message, batch)
    return await _query_success(
        bundle, choice, asked, fallback, batch, narrator, agent_name, name
    )


async def _run_direct(*, bundle, choice, asked, fallback, sql_runner, writer, narrator, agent_name, dashboard_name_text) -> TurnResult:
    if not bundle.query_tables and not bundle.tables:
        return _query_failure(bundle, choice, asked, fallback, COULD_NOT_ANSWER)
    statement_list, sentence = await writer(None)
    accepted, reason = accept_statements(statement_list)
    if reason or not accepted:
        return _query_failure(bundle, choice, asked, fallback, COULD_NOT_ANSWER)
    batch = await sql_runner(accepted)
    if not batch.ok and batch.retryable:
        statement_list, sentence = await writer(batch.message)
        accepted, reason = accept_statements(statement_list)
        if reason or not accepted:
            return _query_failure(bundle, choice, asked, fallback, COULD_NOT_ANSWER)
        batch = await sql_runner(accepted)
    if not batch.ok:
        message = batch.message if batch.message in _KEPT_ERRORS else COULD_NOT_ANSWER
        return _query_failure(bundle, choice, asked, fallback, message, batch)
    if sentence:
        async def _keep(_columns, _rows, path):
            return f"{sentence} {path}".strip()
        narrator = _keep
    return await _query_success(bundle, choice, asked, fallback, batch, narrator, agent_name, dashboard_name_text)


async def _query_success(bundle, choice, asked, fallback, batch: SqlBatch, narrator, agent_name, dashboard_name_text) -> TurnResult:
    last = batch.statements[-1]
    chart = "" if not last.rows else chart_kind(last.columns, last.rows)
    path = _path_sentence(agent_name, dashboard_name_text, fallback)
    if not last.rows:
        content = f"{NO_ROWS} {path}"
    else:
        content = await narrator(last.columns, last.rows, path)
        if path not in content:
            content = f"{content} {path}".strip()
    recorded = [{"sql": item.sql, "tables": item.tables} for item in batch.statements]
    return TurnResult(
        kind="query",
        content=content,
        agent_id=(asked or {}).get("agent_id") if asked else None,
        agent_name=agent_name,
        sql=last.sql,
        result={"columns": last.columns, "rows": last.rows},
        trace=_trace(bundle, choice, asked=asked, fallback=fallback, statements=recorded, chart=chart),
    )


def _access(bundle, choice) -> TurnResult:
    return TurnResult(kind="error", content=ACCESS, trace=_trace(bundle, choice, asked=None, fallback=None, statements=[], chart=""))


def _query_failure(bundle, choice, asked, fallback, message, batch: SqlBatch | None = None) -> TurnResult:
    recorded = [{"sql": item.sql, "tables": item.tables} for item in (batch.statements if batch else [])]
    return TurnResult(
        kind="error",
        content=message,
        trace=_trace(bundle, choice, asked=asked, fallback=fallback, statements=recorded, chart=""),
    )


def statement_tables(sql: str) -> list[str]:
    return table_names(sql)
