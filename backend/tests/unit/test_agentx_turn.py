import json
import re

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import AccountBase, SystemBase
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXMemory, AgentXMessage, AgentXProfile, AgentXTask
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.runtime.gateway import AgentXGateway
from app.agentx.runtime.tools import execute
from app.agentx.runtime.turn import run_turn
from app.ai_gateway.models.provider import AIModelEndpoint, AIProvider
from app.ai_gateway.schemas.chat import (
    ChatCompletionChoice,
    ChatCompletionMessage,
    ChatCompletionResponse,
    FunctionCall,
    ToolCall,
)
PROVIDER_TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
WS_A = "11111111-1111-1111-1111-111111111111"
WS_B = "22222222-2222-2222-2222-222222222222"
WS_A_USER = {"id": "u1", "workspace_id": WS_A, "is_account_admin": True, "workspace_role": "workspace_admin"}


class FakeGateway:
    def complete(self, model_endpoint_id, messages, tools):
        return {"content": "Here is a draft.", "tool_calls": []}


class WriteToolGateway:
    def complete(self, model_endpoint_id, messages, tools):
        return {
            "content": "I need to update the catalog.",
            "tool_calls": [
                {
                    "name": "catalog.update",
                    "arguments": {"id": "asset-1", "title": "Sales"},
                    "target": "asset-1",
                    "summary": "Update catalog asset asset-1",
                }
            ],
        }


def _setup(user=None, default_model_endpoint_id=1):
    user = user or ADMIN
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            AgentXProfile.__table__,
            AgentXChannel.__table__,
            AgentXMessage.__table__,
            AgentXTask.__table__,
            AgentXApproval.__table__,
            AgentXMemory.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    profile = GetProfile(db).execute(user, default_model_endpoint_id=default_model_endpoint_id)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    return db, user, channel, profile


def _account_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    AccountBase.metadata.create_all(bind=engine, tables=[AIProvider.__table__, AIModelEndpoint.__table__])
    db = sessionmaker(bind=engine)()
    db.add(AIProvider(id=1, name="openai", provider_type="openai", workspace_id=None))
    db.commit()
    return db


def _endpoint(db, *, name, workspace_id, is_active=True, is_default=False, provider_id=1):
    row = AIModelEndpoint(
        name=name,
        workspace_id=workspace_id,
        provider_id=provider_id,
        upstream_model_name=name,
        is_active=is_active,
        is_default=is_default,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_empty_message_is_400():
    db, user, channel, _profile = _setup()
    with pytest.raises(HTTPException) as exc:
        list(run_turn(db, user, channel.id, "   ", gateway=FakeGateway()))
    assert exc.value.status_code == 400
    assert exc.value.detail == "Message is empty."
    assert db.query(AgentXMessage).count() == 0


def test_turn_writes_assistant_message():
    db, user, channel, _profile = _setup()
    events = list(run_turn(db, user, channel.id, "Summarize failed jobs", gateway=FakeGateway()))
    assert any(event["type"] == "assistant" and "draft" in event["content"] for event in events)
    stored = {message.role: message for message in db.query(AgentXMessage).all()}
    assert set(stored) == {"user", "assistant"}
    assert stored["user"].content == "Summarize failed jobs"
    assert "draft" in stored["assistant"].content
    assert stored["user"].user_id == "u1"
    assert stored["assistant"].channel_id == channel.id


def test_missing_model_is_400():
    db, user, channel, profile = _setup()
    profile.model_endpoint_id = None
    db.commit()
    with pytest.raises(HTTPException) as exc:
        list(run_turn(db, user, channel.id, "Hello", gateway=FakeGateway()))
    assert exc.value.status_code == 400
    assert exc.value.detail == "The selected AgentX model is not available."
    assert db.query(AgentXMessage).count() == 0


def test_write_tool_creates_pending_approval_without_executing(monkeypatch):
    db, user, channel, _profile = _setup()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append({"name": name, "arguments": arguments, "kwargs": kwargs})
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    events = list(run_turn(db, user, channel.id, "Update the sales asset", gateway=WriteToolGateway()))
    approvals = db.query(AgentXApproval).all()
    assert len(approvals) == 1
    assert approvals[0].status == "pending"
    assert approvals[0].action == "catalog.update"
    assert approvals[0].user_id == "u1"
    assert approvals[0].workspace_id == "w1"
    assert executed == []
    assert any(event["type"] == "approval" for event in events)
    task = db.query(AgentXTask).filter_by(id=approvals[0].task_id).one()
    assert task.status == "waiting"
    pending_steps = [step for step in (task.steps or []) if step.get("approval_id") == approvals[0].id]
    assert pending_steps
    assert pending_steps[0]["arguments"] == {"id": "asset-1", "title": "Sales"}
    stored = db.query(AgentXMessage).all()
    assert {message.role for message in stored} == {"user", "assistant"}
    assert all(message.role in {"user", "assistant", "system"} for message in stored)


def test_inactive_or_foreign_model_is_400_when_account_db_provided():
    db, user, channel, profile = _setup(user=WS_A_USER, default_model_endpoint_id=1)
    account_db = _account_db()
    inactive = _endpoint(account_db, name="off", workspace_id=WS_A, is_active=False)
    foreign = _endpoint(account_db, name="other", workspace_id=WS_B)
    allowed = _endpoint(account_db, name="ok", workspace_id=WS_A)
    for bad_id in (inactive.id, foreign.id, 9999):
        profile.model_endpoint_id = bad_id
        db.commit()
        with pytest.raises(HTTPException) as exc:
            list(run_turn(db, user, channel.id, "Hello", gateway=FakeGateway(), account_db=account_db))
        assert exc.value.status_code == 400
        assert exc.value.detail == "The selected AgentX model is not available."
    assert db.query(AgentXMessage).count() == 0
    profile.model_endpoint_id = allowed.id
    db.commit()
    events = list(run_turn(db, user, channel.id, "Hello", gateway=FakeGateway(), account_db=account_db))
    assert any(event["type"] == "assistant" for event in events)


def test_read_tool_runs_without_approval(monkeypatch):
    db, user, channel, _profile = _setup()
    executed = []

    class ReadToolGateway:
        def __init__(self):
            self.calls = 0
            self.seen_messages = []

        def complete(self, model_endpoint_id, messages, tools):
            self.calls += 1
            self.seen_messages.append(messages)
            if self.calls == 1:
                return {
                    "content": "",
                    "tool_calls": [{"id": "call_1", "name": "catalog.search", "arguments": {"q": "sales"}}],
                }
            return {"content": "Found two jobs.", "tool_calls": []}

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name, "items": []}

    gateway = ReadToolGateway()
    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    events = list(run_turn(db, user, channel.id, "Search catalog", gateway=gateway))
    assert executed == ["catalog.search"]
    assert gateway.calls == 2
    follow_up = gateway.seen_messages[1]
    assert any(message.get("role") == "tool" and message.get("tool_call_id") == "call_1" for message in follow_up)
    assert db.query(AgentXApproval).count() == 0
    assert any(event["type"] == "tool" for event in events)
    assert any(event["type"] == "assistant" and "Found two jobs." in event["content"] for event in events)
    stored = {message.role: message for message in db.query(AgentXMessage).all()}
    assert stored["assistant"].content == "Found two jobs."


def test_read_tool_loop_stops_at_step_cap(monkeypatch):
    db, user, channel, _profile = _setup()
    executed = []

    class LoopingGateway:
        def __init__(self):
            self.calls = 0

        def complete(self, model_endpoint_id, messages, tools):
            self.calls += 1
            return {
                "content": f"step-{self.calls}",
                "tool_calls": [{"id": f"call_{self.calls}", "name": "catalog.search", "arguments": {"q": "sales"}}],
            }

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    gateway = LoopingGateway()
    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    events = list(run_turn(db, user, channel.id, "Keep searching", gateway=gateway))
    assert gateway.calls == 4
    assert executed == ["catalog.search"] * 4
    stored = {message.role: message for message in db.query(AgentXMessage).all()}
    assert stored["assistant"].content == "step-4"
    assert any(event["type"] == "assistant" and event["content"] == "step-4" for event in events)


def test_turn_includes_open_tasks_in_context():
    db, user, channel, profile = _setup()
    db.add(
        AgentXTask(
            id=new_id("axt"),
            workspace_id="w1",
            user_id="u1",
            profile_id=profile.id,
            channel_id=channel.id,
            title="Review failed jobs",
            status="waiting",
            steps=[],
        )
    )
    db.commit()
    seen = {}

    class CapturingGateway:
        def complete(self, model_endpoint_id, messages, tools):
            seen["messages"] = messages
            return {"content": "Here is a draft.", "tool_calls": []}

    list(run_turn(db, user, channel.id, "What is waiting?", gateway=CapturingGateway()))
    blob = json.dumps(seen["messages"])
    assert "Review failed jobs" in blob
    assert "waiting" in blob


def test_unknown_tool_is_rejected():
    with pytest.raises(ValueError, match="Unknown tool"):
        execute("not.a.real.tool", {"q": "x"})


def test_agentx_gateway_maps_tool_names_and_preserves_tool_messages(monkeypatch):
    account_db = _account_db()
    endpoint = _endpoint(account_db, name="ok", workspace_id=WS_A)
    captured = {}

    async def fake_chat_complete(db, request, workspace_id=None, user_id=None, caller_type="direct_api", caller_id=None):
        captured["request"] = request
        return ChatCompletionResponse(
            id="cmpl-1",
            model=str(endpoint.id),
            choices=[
                ChatCompletionChoice(
                    message=ChatCompletionMessage(
                        role="assistant",
                        content=None,
                        tool_calls=[
                            ToolCall(
                                id="call_9",
                                function=FunctionCall(name="catalog_search", arguments='{"q":"sales"}'),
                            )
                        ],
                    )
                )
            ],
        )

    monkeypatch.setattr("app.agentx.runtime.gateway.GatewayService.chat_complete", fake_chat_complete)
    gateway = AgentXGateway(account_db, WS_A_USER)
    messages = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "catalog.search", "arguments": '{"q":"sales"}'},
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "name": "catalog.search",
            "content": '{"ok": true}',
        },
    ]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "catalog.search",
                "description": "Search the workspace catalog.",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            },
        }
    ]
    result = gateway.complete(endpoint.id, messages, tools)
    request = captured["request"]
    sent_name = request.tools[0].function.name
    assert PROVIDER_TOOL_NAME.fullmatch(sent_name)
    assert sent_name == "catalog_search"
    assistant = request.messages[0]
    assert assistant.tool_calls is not None
    assert assistant.tool_calls[0].id == "call_1"
    assert assistant.tool_calls[0].function.name == "catalog_search"
    assert assistant.tool_calls[0].function.arguments == '{"q":"sales"}'
    tool_message = request.messages[1]
    assert tool_message.role == "tool"
    assert tool_message.tool_call_id == "call_1"
    assert tool_message.name == "catalog_search"
    assert tool_message.content == '{"ok": true}'
    assert result["tool_calls"][0]["name"] == "catalog.search"
    assert result["tool_calls"][0]["id"] == "call_9"


def test_agentx_gateway_rejects_missing_endpoint_without_synthesizing(monkeypatch):
    account_db = _account_db()
    _endpoint(account_db, name="ok", workspace_id=WS_A)
    before = account_db.query(AIModelEndpoint).count()
    called = {"n": 0}

    async def fake_chat_complete(*args, **kwargs):
        called["n"] += 1
        raise AssertionError("GatewayService.chat_complete should not run for a missing AgentX model")

    monkeypatch.setattr("app.agentx.runtime.gateway.GatewayService.chat_complete", fake_chat_complete)
    gateway = AgentXGateway(account_db, WS_A_USER)
    with pytest.raises(HTTPException) as exc:
        gateway.complete(9999, [{"role": "user", "content": "Hello"}], [])
    assert exc.value.status_code == 400
    assert exc.value.detail == "The selected AgentX model is not available."
    assert called["n"] == 0
    assert account_db.query(AIModelEndpoint).count() == before
