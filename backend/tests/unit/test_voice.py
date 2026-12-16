"""Voice plans CompassX lines and refuses anything that would change data."""

import pytest

from app.voice.lines import Action, admit, is_stop, parse_line, spoken_place
from app.voice.plan import Trace, VoiceAsset, actions_from_text, fallback_plan, stream_plan


WIND = [
    VoiceAsset("dashboard", "wind-1", "Wind Data Observability – Engineering Monitoring V0.1"),
    VoiceAsset("dashboard", "wind-2", "Wind Data Observability – Engineering Monitoring V0.2"),
    VoiceAsset("dashboard", "solar", "Solar Data Observability – Engineering Monitoring V0.1"),
    VoiceAsset("notebook", "nb-1", "Turbine notebook", path="notebooks/turbine.ipynb"),
    VoiceAsset("table", "uat.obs.wind_daily", "uat.obs.wind_daily"),
    VoiceAsset("agent", "3", "Wind Issue Chat"),
]


def test_navigation_phrases_skip_the_model():
    assert spoken_place("Open the SQL editor!") == "sql"
    assert spoken_place("go to notebooks") == "notebooks"
    assert spoken_place("show me monitoring") == "monitoring"
    assert spoken_place("move to dashboard") == "dashboards"
    assert spoken_place("move to the dashboard page please") == "dashboards"
    assert spoken_place("So dashboards Thank you") == "dashboards"
    assert spoken_place("Could you switch this screen over to jobs") == "jobs"
    assert spoken_place("how many jobs are there") is None
    assert spoken_place("open the wind dashboard") is None
    assert is_stop("Never mind")


def test_open_the_newer_wind_dashboard():
    actions = fallback_plan("open the wind dashboard", WIND)
    assert [item.verb for item in actions] == ["say", "open", "done"]
    assert actions[1].kind == "dashboard"
    assert actions[1].id == "wind-2"


def test_a_delete_does_not_open_or_ask():
    actions = fallback_plan("delete the wind dashboard", WIND)
    assert [item.verb for item in actions] == ["say", "done"]
    assert "does not change data" in actions[0].text


def test_a_question_asks_nova_even_when_a_dashboard_matches():
    actions = fallback_plan("what is wind generation this week", WIND)
    assert [item.verb for item in actions] == ["say", "ask", "done"]
    assert "generation" in actions[1].text


def test_two_different_matches_do_not_open():
    assets = [
        VoiceAsset("dashboard", "a", "Harbor Wind"),
        VoiceAsset("dashboard", "b", "Inland Wind"),
    ]
    actions = fallback_plan("open the wind dashboard", assets)
    assert [item.verb for item in actions] == ["say", "done"]
    assert "Harbor Wind" in actions[0].text
    assert "Inland Wind" in actions[0].text


def test_the_gate_drops_writes_and_unknown_assets():
    allowed = {"dashboard": {"wind-2"}, "notebook": set(), "agent": set(), "table": set()}
    assert admit(parse_line('delete dashboard "Wind"'), allowed) is None
    assert admit(parse_line("click 10 10"), allowed) is None
    assert admit(parse_line('publish dashboard wind-2 "Wind"'), allowed) is None
    assert admit(parse_line('open dashboard missing "Wind"'), allowed) is None
    opened = admit(parse_line('open dashboard wind-2 "Wind"'), allowed)
    assert opened is not None and opened.id == "wind-2"


async def _chunks(*parts: str):
    for part in parts:
        yield part


@pytest.mark.asyncio
async def test_lines_run_as_the_model_finishes_them_and_writes_are_ignored():
    admitted = []
    async for action in actions_from_text(
        _chunks('say "Opening', ' Wind"\n', 'delete dashboard "Wind"\n', 'open dashboard wind-2 "Wind"\n', 'done "Opened"'),
        WIND,
    ):
        admitted.append(action)
    assert [item.verb for item in admitted] == ["say", "open", "done"]
    assert admitted[1].id == "wind-2"


@pytest.mark.asyncio
async def test_a_model_that_writes_nothing_usable_falls_back():
    async def junk():
        yield 'click 1 2\npublish dashboard "Wind"\n'

    actions = [event async for event in stream_plan("open the wind dashboard", WIND, model_text=junk())]
    lines = [event for event in actions if isinstance(event, Action)]
    assert lines[1].verb == "open"
    assert lines[1].id == "wind-2"
    assert any(isinstance(event, Trace) and event.step == "fallback" for event in actions)


@pytest.mark.asyncio
async def test_a_delete_does_not_reach_the_model():
    async def unused():
        yield 'open dashboard wind-2 "Wind"\n'

    events = [event async for event in stream_plan("delete the wind dashboard", WIND, model_text=unused())]
    actions = [event for event in events if isinstance(event, Action)]
    assert [item.verb for item in actions] == ["say", "done"]
    assert "does not change data" in actions[0].text
    assert any(isinstance(event, Trace) and event.status == "skipped" for event in events)


@pytest.mark.asyncio
async def test_navigation_does_not_consume_the_model_stream():
    called = False

    async def unused():
        nonlocal called
        called = True
        yield 'go home\n'

    events = [event async for event in stream_plan("go to notebooks", [], model_text=unused())]
    actions = [event for event in events if isinstance(event, Action)]
    assert [item.place or item.verb for item in actions] == ["say", "notebooks", "done"]
    assert called is False
    assert any(isinstance(event, Trace) and "No model" in event.detail for event in events)


@pytest.mark.asyncio
async def test_a_question_does_not_wait_for_the_planner_model():
    called = False

    async def unused():
        nonlocal called
        called = True
        yield 'ask "later"\n'

    events = [event async for event in stream_plan("how many tables are there", [], model_text=unused())]
    actions = [event for event in events if isinstance(event, Action)]
    assert called is False
    assert any(action.verb == "ask" and "tables" in action.text for action in actions)
    assert any(isinstance(event, Trace) and event.status == "skipped" for event in events)


@pytest.mark.asyncio
async def test_a_failed_model_is_traced_before_nova_is_asked():
    async def broken():
        raise RuntimeError("404 Resource not found")
        yield ""

    events = [
        event
        async for event in stream_plan("compare yesterday with last week", WIND, model="gpt-5.4-nano", model_text=broken())
    ]
    failed = next(event for event in events if isinstance(event, Trace) and event.status == "failed")
    assert failed.model == "gpt-5.4-nano"
    assert "404" in failed.detail
    actions = [event for event in events if isinstance(event, Action)]
    assert any(action.verb == "ask" for action in actions)


def test_a_failed_model_that_asks_nova_is_classified_as_asked():
    from app.voice.store import classify

    status, outcome = classify(["calling", "failed", "used"], ["say", "ask", "done"])
    assert status == "failed"
    assert outcome == "asked"


def test_notebook_open_keeps_the_stored_path():
    actions = fallback_plan("open the turbine notebook", WIND)
    opened = next(item for item in actions if item.verb == "open")
    assert opened.kind == "notebook"
    assert opened.path == "notebooks/turbine.ipynb"
    assert isinstance(opened, Action)
