"""Ask chooses one source, shows an agent's own answer, and falls back to read-only SQL."""

import asyncio

import pytest

pytest_plugins = ["tests.unit.test_workspace_ontology"]

from app.ask.decide import Choice, decide
from app.ask.search import AssetHit, SearchBundle, SnippetHit, prefer_versions
from app.ask.sql_guard import accept_statements, statement_error
from app.ask.turn import AgentInfo, AgentRun, SqlBatch, StatementResult, run_turn


def _wind_bundle() -> SearchBundle:
    return SearchBundle(
        dashboards=[
            AssetHit("solar", "Solar Data Observability – Engineering Monitoring V0.1"),
            AssetHit("wind-1", "Wind Data Observability – Engineering Monitoring V0.1"),
            AssetHit("wind-2", "Wind Data Observability – Engineering Monitoring V0.2"),
        ],
        agents=[
            AssetHit("3", "Wind Issue Chat", "Wind site questions"),
            AssetHit("4", "Proactive Agent", "General monitoring"),
        ],
        snippets=[
            SnippetHit("s1", "Maniyachi", "Maniyachi wind turbine data uses numeric string sensor tag columns."),
            SnippetHit("s2", "Optimal", "Hourly availability is optimal at ninety-five percent or higher."),
        ],
        tables=[AssetHit("uat.obs.wind_data_availability_daily", "uat.obs.wind_data_availability_daily")],
        query_tables=[],
    )


def test_wind_snippet_selects_the_newer_wind_dashboard_and_its_agent():
    choice = decide("how is maniyachi data availability last 7 days", _wind_bundle())
    assert choice.action == "ask_agent"
    assert choice.dashboard_id == "wind-2"
    assert choice.agent_id == "3"
    assert "solar" not in choice.sentence.lower()


def test_higher_version_wins_when_the_stem_matches():
    chosen = prefer_versions(
        [
            AssetHit("a", "Wind Data Observability V0.1"),
            AssetHit("b", "Wind Data Observability V0.2"),
        ]
    )
    assert [hit.id for hit in chosen] == ["b"]


def test_a_wind_question_is_not_blocked_by_a_solar_catalog_path():
    bundle = SearchBundle(
        dashboards=[
            AssetHit("apex", "Apex Solar Intelligence Suite"),
            AssetHit("wind", "BluConnect Page 4 Wind Mirror"),
            AssetHit("helios", "Helios Solar Executive Command"),
            AssetHit("portal", "Solar Operations Executive Portal"),
        ],
        snippets=[
            SnippetHit("n", "Notebook", "Notebook solar_ecg_dev_default.default.wind_turbine_autoencoder."),
            SnippetHit("w", "Wind", "Daily generation report synthetic metrics for wind assets"),
        ],
    )
    choice = decide("what is wind data availability", bundle)
    assert choice.action == "use_dashboard"
    assert choice.dashboard_id == "wind"


def test_runtime_payload_keeps_the_agent_answer_and_the_choice():
    from app.agent_runtime.sandbox_tools import answer_payload

    payload = answer_payload({
        "messages": [
            {"role": "user", "content": "availability"},
            {
                "role": "assistant",
                "content": "The site averaged 97.9%.",
                "kind": "agent",
                "agent_name": "Wind Issue Chat",
                "sql": None,
                "result": {"columns": ["day", "availability"], "rows": [["2026-12-08", 97.9], ["2026-12-09", 98.1]]},
                "trace": {
                    "chart": "line",
                    "choice": "Wind V0.2 fits.",
                    "options": [{"id": "wind", "name": "Wind V0.2"}],
                    "snippets": [{"text": "Maniyachi is a wind site."}],
                    "search": {"tables": [{"name": "uat.obs.wind_data_availability_daily"}]},
                },
            },
        ]
    })
    assert payload["answer"] == "The site averaged 97.9%."
    assert payload["agent_name"] == "Wind Issue Chat"
    assert payload["chart"] == "line"
    assert payload["options"] == [{"id": "wind", "name": "Wind V0.2"}]
    assert payload["tables"] == ["uat.obs.wind_data_availability_daily"]


def test_two_domains_ask_which_dashboard():
    bundle = SearchBundle(
        dashboards=[
            AssetHit("solar", "Solar Data Observability V0.1"),
            AssetHit("wind", "Wind Data Observability V0.2"),
        ],
        snippets=[SnippetHit("s", "Both", "A general availability definition.")],
    )
    choice = decide("how is site availability looking", bundle)
    assert choice.action == "clarify"
    assert {item["id"] for item in choice.options} == {"solar", "wind"}


def test_read_only_guard_rejects_writes_and_keeps_six():
    assert statement_error("INSERT INTO t VALUES (1)")
    assert statement_error("SELECT 1; SELECT 2")
    assert statement_error("")
    assert statement_error("SELECT 1") is None
    accepted, reason = accept_statements([f"SELECT {index}" for index in range(7)])
    assert reason is None
    assert accepted == [f"SELECT {index}" for index in range(6)]
    rejected, reason = accept_statements(["INSERT INTO t VALUES (1)"])
    assert rejected == []
    assert reason


def _runner_factory(text="97.9% average", fail=False):
    seen = []

    async def runner(agent_id, question, session_id):
        seen.append((agent_id, question, session_id))
        if fail:
            return AgentRun(ok=False, text="", session_id=session_id or 10, error="could not reach its datasets")
        return AgentRun(ok=True, text=text, session_id=session_id or 10)

    return seen, runner


def _sql_factory(rows=None, fail_times=0):
    calls = []
    state = {"fails": fail_times}

    async def runner(statements):
        calls.append(list(statements))
        if state["fails"] > 0:
            state["fails"] -= 1
            return SqlBatch(ok=False, retryable=True, message="engine error")
        body = rows if rows is not None else [["2026-12-08", 97.9], ["2026-12-09", 98.1]]
        last = statements[-1]
        return SqlBatch(
            ok=True,
            retryable=False,
            message="",
            statements=[StatementResult(sql=last, tables=["site"], columns=["day", "availability"], rows=body)],
        )

    return calls, runner


async def _narrator(columns, rows, path):
    return f"Healthy. {path}"


async def _writer(error):
    return (["SELECT day, availability FROM site"], "Healthy.")


def test_agent_answer_is_stored_unchanged_and_the_session_is_reused():
    seen, runner = _runner_factory("The site averaged 97.9%.")
    sessions = {}

    async def once():
        return await run_turn(
            question="availability",
            bundle=_wind_bundle(),
            sessions=sessions,
            choice=Choice(action="ask_agent", agent_id="3", dashboard_id="wind-2", question="availability", sentence="Wind fits."),
            can_browse=lambda kind, asset_id: True,
            agent_info=lambda agent_id: AgentInfo("Wind Issue Chat", False, True),
            agent_runner=runner,
            dashboard_sql=lambda dashboard_id: ["SELECT availability FROM site"],
            dashboard_name=lambda dashboard_id: "Wind V0.2",
            sql_runner=_sql_factory()[1],
            writer=_writer,
            narrator=_narrator,
        )

    first = asyncio.run(once())
    assert first.kind == "agent"
    assert first.content == "The site averaged 97.9%."
    assert first.agent_name == "Wind Issue Chat"
    assert seen[0][2] is None
    second = asyncio.run(once())
    assert seen[1][2] == 10
    assert second.child_session_id == 10


def test_agent_error_runs_the_dashboard_sql_unchanged():
    seen, runner = _runner_factory(fail=True)
    calls, sql_runner = _sql_factory()

    result = asyncio.run(
        run_turn(
            question="availability",
            bundle=_wind_bundle(),
            sessions={},
            choice=Choice(action="ask_agent", agent_id="3", dashboard_id="wind-2", question="availability", sentence="Wind fits."),
            can_browse=lambda kind, asset_id: True,
            agent_info=lambda agent_id: AgentInfo("Wind Issue Chat", False, True),
            agent_runner=runner,
            dashboard_sql=lambda dashboard_id: ["SELECT availability FROM site"],
            dashboard_name=lambda dashboard_id: "Wind V0.2",
            sql_runner=sql_runner,
            writer=_writer,
            narrator=_narrator,
        )
    )
    assert calls == [["SELECT availability FROM site"]]
    assert result.kind == "query"
    assert result.trace["fallback"] == "could not reach its datasets"
    assert result.trace["chart"] == "line"
    assert "Ran the Wind V0.2 dataset" in result.content


def test_inaccessible_agent_does_not_query():
    calls, sql_runner = _sql_factory()
    seen, runner = _runner_factory()
    result = asyncio.run(
        run_turn(
            question="availability",
            bundle=_wind_bundle(),
            sessions={},
            choice=Choice(action="ask_agent", agent_id="3", dashboard_id="wind-2", question="availability", sentence="Wind fits."),
            can_browse=lambda kind, asset_id: False,
            agent_info=lambda agent_id: AgentInfo("Wind Issue Chat", False, True),
            agent_runner=runner,
            dashboard_sql=lambda dashboard_id: ["SELECT 1"],
            dashboard_name=lambda dashboard_id: "Wind",
            sql_runner=sql_runner,
            writer=_writer,
            narrator=_narrator,
        )
    )
    assert result.kind == "error"
    assert result.content == "You don't have access to that source."
    assert seen == []
    assert calls == []


def test_insert_is_rejected_before_the_warehouse_and_a_retry_is_one_extra_call():
    calls, sql_runner = _sql_factory(fail_times=1)
    writes = []

    async def writer(error):
        writes.append(error)
        if error:
            return (["SELECT day, availability FROM site"], "Recovered.")
        return (["INSERT INTO site VALUES (1)"], "no")

    bundle = SearchBundle(query_tables=[object()], tables=[AssetHit("t", "t")])
    result = asyncio.run(
        run_turn(
            question="availability",
            bundle=bundle,
            sessions={},
            choice=Choice(action="query", sentence="Query the warehouse."),
            can_browse=lambda kind, asset_id: True,
            agent_info=lambda agent_id: None,
            agent_runner=_runner_factory()[1],
            dashboard_sql=lambda dashboard_id: [],
            dashboard_name=lambda dashboard_id: "",
            sql_runner=sql_runner,
            writer=writer,
            narrator=_narrator,
        )
    )
    assert calls == []
    assert result.kind == "error"
    assert writes == [None]


def test_zero_rows_stay_a_query():
    calls, sql_runner = _sql_factory(rows=[])
    bundle = SearchBundle(query_tables=[object()], tables=[AssetHit("t", "t")])

    async def writer(error):
        return (["SELECT day, availability FROM site"], "")

    result = asyncio.run(
        run_turn(
            question="availability",
            bundle=bundle,
            sessions={},
            choice=Choice(action="query", sentence="Query the warehouse."),
            can_browse=lambda kind, asset_id: True,
            agent_info=lambda agent_id: None,
            agent_runner=_runner_factory()[1],
            dashboard_sql=lambda dashboard_id: [],
            dashboard_name=lambda dashboard_id: "",
            sql_runner=sql_runner,
            writer=writer,
            narrator=_narrator,
        )
    )
    assert result.kind == "query"
    assert result.content.startswith("The window had no rows.")
    assert result.trace["chart"] == ""


def test_snippet_hits_rank_published_page_before_matching_snippet(account_db):
    from app.ask.service import _snippet_hits
    from app.database import AccountBase
    from app.governance.privileges import Privilege
    from app.governance.resolver import Principal
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page
    from app.ontology.models.ontology import OntologyNode
    from tests.unit.test_workspace_ontology import _snippet

    AccountBase.metadata.create_all(account_db.get_bind(), tables=[OntologyNode.__table__])

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    account_db.flush()
    grant(account_db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Net revenue",
        description="Ontology page definition of revenue.",
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(account_db, page, user_id="editor", role="analyst")
    account_db.add(
        _snippet(
            "snip-net-revenue",
            title="Net revenue",
            body="Catalog snippet definition of revenue.",
        )
    )
    account_db.flush()

    class _Guard:
        workspace_id = "ws"
        principal = Principal(id="member-u", workspace_roles={"ws": "analyst"})

        def can(self, privilege, securable):
            return privilege in (Privilege.SELECT, Privilege.BROWSE)

    hits = _snippet_hits(account_db, _Guard(), "explain net revenue")
    narrator_snippets = [hit.line for hit in hits[:8]]
    joined = "\n".join(narrator_snippets)
    page_pos = joined.index("Net revenue")
    snippet_pos = joined.index("Catalog snippet definition of revenue.")
    assert page_pos < snippet_pos
