import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.channels.application.list_messages import ListMessages
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXMemory, AgentXMessage, AgentXProfile, AgentXTask
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.runtime.approvals import create_approval
from app.agentx.runtime.resolve_approval import ResolveApproval
from app.agentx.runtime.turn import run_turn

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER = {"id": "u2", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER_WORKSPACE = {"id": "u1", "workspace_id": "w2", "is_account_admin": True, "workspace_role": "workspace_admin"}
MEMBER = {"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"}


class FakeGateway:
    def complete(self, model_endpoint_id, messages, tools):
        return {"content": "Still waiting on that write.", "tool_calls": []}


class FollowUpGateway:
    def __init__(self, content="Job daily-sales finished."):
        self.content = content
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        return {"content": self.content, "tool_calls": []}


def _approve(db, user, approval_id, gateway=None):
    return ResolveApproval(db, gateway=gateway or FakeGateway()).execute(user, approval_id, "approved")


ORIGINAL_JOB_ARGS = {"name": "daily-sales", "force": True, "note": "nightly-window"}


def _pending(
    *,
    include_messages=False,
    action="jobs.run",
    target="daily-sales",
    summary="Run job daily-sales",
    arguments=None,
    tool_call_id="call_approve_1",
):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    tables = [
        AgentXProfile.__table__,
        AgentXChannel.__table__,
        AgentXTask.__table__,
        AgentXApproval.__table__,
        AgentXMessage.__table__,
        AgentXMemory.__table__,
    ]
    SystemBase.metadata.create_all(bind=engine, tables=tables)
    db = sessionmaker(bind=engine)()
    user = dict(ADMIN)
    profile = GetProfile(db).execute(user, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id).one()
    task = AgentXTask(
        id=new_id("axt"),
        workspace_id="w1",
        user_id="u1",
        profile_id=profile.id,
        channel_id=channel.id,
        title="Run job",
        status="active",
        steps=[],
    )
    db.add(task)
    db.commit()
    approval = create_approval(
        db,
        user,
        task,
        action,
        target,
        summary,
        arguments=arguments,
        tool_call_id=tool_call_id,
    )
    return db, user, approval, task, channel


def test_deny_stops_action():
    db, user, approval, task, _channel = _pending()
    denied = ResolveApproval(db).execute(user, approval.id, "denied")
    db.refresh(task)
    assert denied.status == "denied"
    assert task.status == "failed"


def test_approve_resumes_task():
    db, user, approval, task, _channel = _pending()
    approved = _approve(db, user, approval.id)
    db.refresh(task)
    assert approved.status == "approved"
    assert task.status == "done"


def test_resolve_sets_resolved_at():
    db, user, approval, _task, _channel = _pending()
    resolved = _approve(db, user, approval.id)
    db.refresh(approval)
    assert resolved.resolved_at is not None
    assert approval.resolved_at is not None


def test_non_pending_approval_is_400():
    db, user, approval, task, _channel = _pending()
    _approve(db, user, approval.id)
    with pytest.raises(HTTPException) as exc:
        ResolveApproval(db).execute(user, approval.id, "denied")
    assert exc.value.status_code == 400
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "approved"
    assert task.status == "done"


def test_invalid_decision_is_400():
    db, user, approval, task, _channel = _pending()
    for decision in ("approve", "deny", "yes", "", None, "APPROVED"):
        with pytest.raises(HTTPException) as exc:
            ResolveApproval(db).execute(user, approval.id, decision)
        assert exc.value.status_code == 400
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert approval.resolved_at is None
    assert task.status == "waiting"


def test_other_user_gets_404():
    db, user, approval, task, _channel = _pending()
    GetProfile(db).execute(OTHER, default_model_endpoint_id=1)
    for caller in (OTHER, OTHER_WORKSPACE):
        with pytest.raises(HTTPException) as exc:
            ResolveApproval(db).execute(caller, approval.id, "approved")
        assert exc.value.status_code == 404
        assert exc.value.detail == "approval not found"
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert task.status == "waiting"


def test_member_gets_403():
    db, _user, approval, task, _channel = _pending()
    with pytest.raises(HTTPException) as exc:
        ResolveApproval(db).execute(MEMBER, approval.id, "approved")
    assert exc.value.status_code == 403
    assert exc.value.detail == "AgentX is available to workspace admins and developers."
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert task.status == "waiting"


def test_approve_executes_known_tool(monkeypatch):
    db, user, approval, task, _channel = _pending()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append({"name": name, "arguments": arguments, "kwargs": kwargs})
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    approved = _approve(db, user, approval.id)
    db.refresh(task)
    assert approved.status == "approved"
    assert task.status == "done"
    assert len(executed) == 1
    assert executed[0]["name"] == "jobs.run"


def test_deny_does_not_execute_tool(monkeypatch):
    db, user, approval, task, _channel = _pending()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    denied = ResolveApproval(db).execute(user, approval.id, "denied")
    db.refresh(task)
    assert denied.status == "denied"
    assert task.status == "failed"
    assert executed == []


def test_approve_execute_failure_fails_task_and_records_error(monkeypatch):
    db, user, approval, task, _channel = _pending(include_messages=True)

    def failing_execute(name, arguments=None, **kwargs):
        raise RuntimeError("job runner unavailable")

    monkeypatch.setattr("app.agentx.runtime.tools.execute", failing_execute)
    approved = _approve(db, user, approval.id)
    db.refresh(task)
    assert approved.status == "approved"
    assert task.status == "failed"
    recorded = str(task.steps)
    assert "job runner unavailable" in recorded


def test_approve_execute_failure_posts_error_in_thread(monkeypatch):
    db, user, approval, task, channel = _pending(include_messages=True)

    def failing_execute(name, arguments=None, **kwargs):
        raise RuntimeError("job runner unavailable")

    monkeypatch.setattr("app.agentx.runtime.tools.execute", failing_execute)
    _approve(db, user, approval.id)
    posted = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    assert any("job runner unavailable" in (message.content or "") for message in posted)
    assert any(message.task_id == task.id and message.approval_id == approval.id for message in posted)


def test_unknown_action_is_not_executed(monkeypatch):
    db, user, approval, task, _channel = _pending(action="workspace.custom", target="x", summary="Custom write")
    executed = []
    gateway = FollowUpGateway("The custom action was approved.")

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    approved = _approve(db, user, approval.id, gateway=gateway)
    db.refresh(task)
    assert approved.status == "approved"
    assert task.status == "done"
    assert executed == []
    assert gateway.calls == 1
    tool_messages = [message for message in gateway.seen_messages[0] if message.get("role") == "tool"]
    assert tool_messages
    assert "approved" in tool_messages[-1]["content"].lower()


def test_new_user_message_does_not_auto_approve():
    db, user, approval, task, channel = _pending(include_messages=True)
    list(run_turn(db, user, channel.id, "Please just run it", gateway=FakeGateway()))
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert approval.resolved_at is None
    assert task.status == "waiting"
    stored = db.query(AgentXMessage).filter_by(role="user").all()
    assert any(message.content == "Please just run it" for message in stored)


def test_create_approval_persists_original_arguments():
    db, user, approval, task, _channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    db.refresh(task)
    stored = [step for step in (task.steps or []) if step.get("approval_id") == approval.id]
    assert stored
    assert stored[0]["arguments"] == ORIGINAL_JOB_ARGS
    assert stored[0]["action"] == "jobs.run"


def test_approve_replays_original_arguments(monkeypatch):
    db, user, approval, task, _channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append({"name": name, "arguments": arguments})
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    _approve(db, user, approval.id)
    assert len(executed) == 1
    assert executed[0]["name"] == "jobs.run"
    assert executed[0]["arguments"] == ORIGINAL_JOB_ARGS


def test_approve_resumes_turn_with_follow_up_assistant_message(monkeypatch):
    db, user, approval, task, channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    seen = {}

    class FollowUpGateway:
        def complete(self, model_endpoint_id, messages, tools):
            seen["messages"] = messages
            return {"content": "Job daily-sales finished.", "tool_calls": []}

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments, "ran": "daily-sales"}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    ResolveApproval(db, gateway=FollowUpGateway()).execute(user, approval.id, "approved")
    db.refresh(task)
    assistant = (
        db.query(AgentXMessage)
        .filter_by(channel_id=channel.id, role="assistant")
        .order_by(AgentXMessage.created_at.desc(), AgentXMessage.id.desc())
        .first()
    )
    assert assistant is not None
    assert assistant.content == "Job daily-sales finished."
    assert assistant.task_id == task.id


def test_deny_does_not_call_gateway(monkeypatch):
    db, user, approval, task, channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    calls = {"n": 0}

    class CountingGateway:
        def complete(self, model_endpoint_id, messages, tools):
            calls["n"] += 1
            return {"content": "should not resume", "tool_calls": []}

    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    denied = ResolveApproval(db, gateway=CountingGateway()).execute(user, approval.id, "denied")
    db.refresh(task)
    assert denied.status == "denied"
    assert task.status == "failed"
    assert executed == []
    assert calls["n"] == 0
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id, role="assistant").count() == 0


class WriteThenFollowUpGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "I need to update the catalog.",
                "tool_calls": [
                    {
                        "id": "call_write_1",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    }
                ],
            }
        return {"content": "Catalog asset asset-1 is updated.", "tool_calls": []}


class ReadThenWriteGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "I will search, then update.",
                "tool_calls": [
                    {"id": "call_read_1", "name": "catalog.search", "arguments": {"q": "sales"}},
                    {
                        "id": "call_write_1",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    },
                ],
            }
        return {"content": "Updated after the search.", "tool_calls": []}


class TwoWriteGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "Two writes need approval.",
                "tool_calls": [
                    {
                        "id": "call_write_1",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    },
                    {"id": "call_write_2", "name": "jobs.run", "arguments": {"name": "daily-sales"}},
                ],
            }
        return {"content": "Both writes are done.", "tool_calls": []}


def _turn_setup():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            AgentXProfile.__table__,
            AgentXChannel.__table__,
            AgentXTask.__table__,
            AgentXApproval.__table__,
            AgentXMessage.__table__,
            AgentXMemory.__table__,
        ],
    )
    db = sessionmaker(bind=engine)()
    user = dict(ADMIN)
    profile = GetProfile(db).execute(user, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    return db, user, channel, profile


def test_run_turn_then_default_approve_resumes(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = WriteThenFollowUpGateway()

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Update the sales asset", gateway=gateway))
    approval = db.query(AgentXApproval).one()
    approved = ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")
    task = db.query(AgentXTask).filter_by(id=approval.task_id).one()
    assert approved.status == "approved"
    assert task.status == "done"
    assert gateway.calls == 2
    follow_up = gateway.seen_messages[1]
    assert any(message.get("role") == "assistant" and message.get("tool_calls") for message in follow_up)
    assert any(
        message.get("role") == "tool" and message.get("tool_call_id") == "call_write_1" for message in follow_up
    )
    assistant = (
        db.query(AgentXMessage)
        .filter_by(channel_id=channel.id, role="assistant")
        .order_by(AgentXMessage.created_at.desc(), AgentXMessage.id.desc())
        .first()
    )
    assert assistant.content == "Catalog asset asset-1 is updated."


def test_paused_turn_keeps_prior_read_results(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = ReadThenWriteGateway()

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments, "items": ["sales"]}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Find sales then update", gateway=gateway))
    approval = db.query(AgentXApproval).one()
    ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")
    follow_up = gateway.seen_messages[1]
    tool_ids = [message.get("tool_call_id") for message in follow_up if message.get("role") == "tool"]
    assert "call_read_1" in tool_ids
    assert "call_write_1" in tool_ids
    assistant_with_tools = [
        message for message in follow_up if message.get("role") == "assistant" and message.get("tool_calls")
    ]
    assert assistant_with_tools
    names = []
    for call in assistant_with_tools[-1]["tool_calls"]:
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        names.append(call.get("name") or function.get("name"))
    assert "catalog.search" in names or "catalog_search" in names
    assert "catalog.update" in names or "catalog_update" in names


def test_two_pending_approvals_wait_until_both_resolve(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = TwoWriteGateway()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Update and run", gateway=gateway))
    approvals = {row.action: row for row in db.query(AgentXApproval).all()}
    assert set(approvals) == {"catalog.update", "jobs.run"}
    task = db.query(AgentXTask).filter_by(id=approvals["catalog.update"].task_id).one()
    assert task.status == "waiting"

    ResolveApproval(db, gateway=gateway).execute(user, approvals["catalog.update"].id, "approved")
    db.refresh(task)
    db.refresh(approvals["catalog.update"])
    db.refresh(approvals["jobs.run"])
    assert approvals["catalog.update"].status == "approved"
    assert approvals["jobs.run"].status == "pending"
    assert task.status == "waiting"
    assert gateway.calls == 1
    assert executed == ["catalog.update"]

    ResolveApproval(db, gateway=gateway).execute(user, approvals["jobs.run"].id, "approved")
    db.refresh(task)
    assert task.status == "done"
    assert gateway.calls == 2
    assert executed == ["catalog.update", "jobs.run"]
    follow_up = gateway.seen_messages[1]
    tool_ids = [message.get("tool_call_id") for message in follow_up if message.get("role") == "tool"]
    assert "call_write_1" in tool_ids
    assert "call_write_2" in tool_ids


def test_approve_checks_model_before_executing_write(monkeypatch):
    db, user, approval, task, _channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    profile = db.query(AgentXProfile).one()
    profile.model_endpoint_id = None
    db.commit()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    with pytest.raises(HTTPException) as exc:
        ResolveApproval(db, gateway=FakeGateway()).execute(user, approval.id, "approved")
    assert exc.value.status_code == 400
    assert executed == []
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert task.status == "waiting"


def test_resume_failure_records_error_on_task(monkeypatch):
    db, user, approval, task, channel = _pending(arguments=ORIGINAL_JOB_ARGS)

    class FailingGateway:
        def complete(self, model_endpoint_id, messages, tools):
            raise RuntimeError("gateway down")

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    approved = ResolveApproval(db, gateway=FailingGateway()).execute(user, approval.id, "approved")
    db.refresh(task)
    assert approved.status == "approved"
    assert task.status == "failed"
    assert "gateway down" in str(task.steps)
    posted = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    assert any("gateway down" in (message.content or "") for message in posted)


class SequentialSearchThenUpdateGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "Searching the catalog first.",
                "tool_calls": [{"id": "call_read_1", "name": "catalog.search", "arguments": {"q": "sales"}}],
            }
        if self.calls == 2:
            return {
                "content": "I need to update the sales asset.",
                "tool_calls": [
                    {
                        "id": "call_write_1",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    }
                ],
            }
        return {"content": "Search and update are done.", "tool_calls": []}


def test_sequential_search_then_update_resume_history(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = SequentialSearchThenUpdateGateway()

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments, "items": ["sales"]}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Find sales then update", gateway=gateway))
    stored_roles = {message.role for message in db.query(AgentXMessage).all()}
    assert stored_roles <= {"user", "assistant", "system"}
    approval = db.query(AgentXApproval).one()
    paused = [
        message
        for message in db.query(AgentXMessage).filter_by(channel_id=channel.id, role="assistant").all()
        if message.content in {"Searching the catalog first.", "I need to update the sales asset."}
    ]
    assert len(paused) == 2
    shared = paused[0].created_at
    for message in paused:
        message.created_at = shared
    db.commit()
    task = db.query(AgentXTask).filter_by(id=approval.task_id).one()
    model_steps = [step for step in (task.steps or []) if step.get("kind") == "model_step"]
    assert [step.get("seq") for step in model_steps] == list(range(len(model_steps)))
    ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")
    follow_up = gateway.seen_messages[2]
    roles_and_ids = []
    for message in follow_up:
        if message.get("role") == "assistant" and message.get("tool_calls"):
            call_ids = []
            for call in message["tool_calls"]:
                function = call.get("function") if isinstance(call.get("function"), dict) else {}
                call_ids.append(call.get("id") or function.get("name"))
            roles_and_ids.append(("assistant_tools", tuple(call_ids)))
        elif message.get("role") == "tool":
            roles_and_ids.append(("tool", message.get("tool_call_id")))
    assert ("assistant_tools", ("call_read_1",)) in roles_and_ids
    read_index = roles_and_ids.index(("assistant_tools", ("call_read_1",)))
    assert roles_and_ids[read_index + 1] == ("tool", "call_read_1")
    assert ("assistant_tools", ("call_write_1",)) in roles_and_ids
    write_index = roles_and_ids.index(("assistant_tools", ("call_write_1",)))
    assert write_index > read_index + 1
    assert roles_and_ids[write_index + 1] == ("tool", "call_write_1")
    assistant = (
        db.query(AgentXMessage)
        .filter_by(channel_id=channel.id, role="assistant")
        .order_by(AgentXMessage.created_at.desc(), AgentXMessage.id.desc())
        .first()
    )
    assert assistant.content == "Search and update are done."


def test_paused_turn_does_not_persist_tool_role_messages(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = ReadThenWriteGateway()

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Find sales then update", gateway=gateway))
    assert db.query(AgentXMessage).filter_by(role="tool").count() == 0
    assert {message.role for message in db.query(AgentXMessage).all()} <= {"user", "assistant", "system"}
    approval = db.query(AgentXApproval).one()
    ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")
    assert db.query(AgentXMessage).filter_by(role="tool").count() == 0
    assert {message.role for message in db.query(AgentXMessage).all()} <= {"user", "assistant", "system"}


def test_deny_cancels_sibling_pending_approvals(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = TwoWriteGateway()
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Update and run", gateway=gateway))
    approvals = {row.action: row for row in db.query(AgentXApproval).all()}
    denied = ResolveApproval(db, gateway=gateway).execute(user, approvals["catalog.update"].id, "denied")
    db.refresh(approvals["catalog.update"])
    db.refresh(approvals["jobs.run"])
    task = db.query(AgentXTask).filter_by(id=approvals["catalog.update"].task_id).one()
    assert denied.status == "denied"
    assert approvals["jobs.run"].status == "denied"
    assert approvals["jobs.run"].resolved_at is not None
    assert task.status == "failed"
    with pytest.raises(HTTPException) as exc:
        ResolveApproval(db, gateway=gateway).execute(user, approvals["jobs.run"].id, "approved")
    assert exc.value.status_code == 400
    assert executed == []
    assert gateway.calls == 1


def test_approve_with_account_db_constructs_gateway(monkeypatch):
    db, user, approval, task, channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    constructed = {}

    class FakeAccountGateway:
        def __init__(self, account_db, user=None):
            constructed["account_db"] = account_db
            constructed["user"] = user
            self.calls = 0

        def complete(self, model_endpoint_id, messages, tools):
            self.calls += 1
            constructed["calls"] = self.calls
            return {"content": "Resumed through AgentXGateway.", "tool_calls": []}

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    monkeypatch.setattr("app.agentx.runtime.turn.AgentXGateway", FakeAccountGateway)
    monkeypatch.setattr("app.agentx.runtime.resolve_approval.AgentXGateway", FakeAccountGateway, raising=False)
    account_db = object()
    monkeypatch.setattr(
        "app.agentx.runtime.turn.ListModels.execute",
        lambda self, user: [{"id": 1, "name": "ok", "is_default": True}],
    )
    approved = ResolveApproval(db, account_db=account_db).execute(user, approval.id, "approved")
    db.refresh(task)
    assert approved.status == "approved"
    assert constructed["account_db"] is account_db
    assert constructed["calls"] == 1
    assistant = (
        db.query(AgentXMessage)
        .filter_by(channel_id=channel.id, role="assistant")
        .order_by(AgentXMessage.created_at.desc(), AgentXMessage.id.desc())
        .first()
    )
    assert assistant.content == "Resumed through AgentXGateway."


def test_approve_without_gateway_or_account_db_fails_closed(monkeypatch):
    db, user, approval, task, _channel = _pending(arguments=ORIGINAL_JOB_ARGS)
    executed = []

    def tracking_execute(name, arguments=None, **kwargs):
        executed.append(name)
        return {"ok": True, "tool": name}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    with pytest.raises(HTTPException) as exc:
        ResolveApproval(db).execute(user, approval.id, "approved")
    assert exc.value.status_code == 400
    assert exc.value.detail == "The selected AgentX model is not available."
    assert executed == []
    db.refresh(approval)
    db.refresh(task)
    assert approval.status == "pending"
    assert approval.resolved_at is None
    assert task.status == "waiting"


def _tool_call_ids(message):
    ids = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        ids.append(call.get("id") or function.get("name"))
    return tuple(ids)


def _history_markers(messages):
    markers = []
    for message in messages:
        role = message.get("role")
        if role == "assistant" and message.get("tool_calls"):
            markers.append(("assistant_tools", _tool_call_ids(message)))
        elif role == "tool":
            markers.append(("tool", message.get("tool_call_id")))
        elif role in {"user", "assistant"}:
            markers.append((role, message.get("content")))
    return markers


class LaterUserGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "I need to update the catalog.",
                "tool_calls": [
                    {
                        "id": "call_write_1",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    }
                ],
            }
        if self.calls == 2:
            return {"content": "Catalog asset asset-1 is updated.", "tool_calls": []}
        return {"content": "The later question is answered.", "tool_calls": []}


def test_later_user_message_stays_after_resumed_assistant_reply(monkeypatch):
    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    for _repeat in range(10):
        db, user, channel, _profile = _turn_setup()
        gateway = LaterUserGateway()
        list(run_turn(db, user, channel.id, "Update the sales asset", gateway=gateway))
        approval = db.query(AgentXApproval).one()
        ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")
        list(run_turn(db, user, channel.id, "What happened after the update?", gateway=gateway))

        listed = ListMessages(db).execute(user, channel.id)
        contents = [message.content for message in listed]
        assert contents.index("Catalog asset asset-1 is updated.") < contents.index("What happened after the update?")
        created = [message.created_at for message in listed]
        assert created == sorted(created)
        assert len(created) == len(set(created))

        follow_up = gateway.seen_messages[2]
        markers = _history_markers(follow_up)
        resumed_index = markers.index(("assistant", "Catalog asset asset-1 is updated."))
        later_index = markers.index(("user", "What happened after the update?"))
        assert later_index > resumed_index
        assert markers[-1] == ("user", "What happened after the update?")


class TwoTurnTraceGateway:
    def __init__(self):
        self.calls = 0
        self.seen_messages = []

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        self.seen_messages.append(messages)
        if self.calls == 1:
            return {
                "content": "Searching jobs first.",
                "tool_calls": [{"id": "call_turn1_read", "name": "catalog.search", "arguments": {"q": "jobs"}}],
            }
        if self.calls == 2:
            return {"content": "First turn found the jobs.", "tool_calls": []}
        if self.calls == 3:
            return {
                "content": "Searching sales next.",
                "tool_calls": [{"id": "call_turn2_read", "name": "catalog.search", "arguments": {"q": "sales"}}],
            }
        if self.calls == 4:
            return {
                "content": "I need to update the sales asset.",
                "tool_calls": [
                    {
                        "id": "call_turn2_write",
                        "name": "catalog.update",
                        "arguments": {"id": "asset-1", "title": "Sales"},
                    }
                ],
            }
        return {"content": "Second turn finished the update.", "tool_calls": []}


def test_two_turns_keep_each_turns_traces_with_that_turn(monkeypatch):
    db, user, channel, _profile = _turn_setup()
    gateway = TwoTurnTraceGateway()

    def tracking_execute(name, arguments=None, **kwargs):
        return {"ok": True, "tool": name, "arguments": arguments, "items": ["ok"]}

    monkeypatch.setattr("app.agentx.runtime.tools.execute", tracking_execute)
    list(run_turn(db, user, channel.id, "Find the jobs", gateway=gateway))
    list(run_turn(db, user, channel.id, "Find sales then update", gateway=gateway))
    approval = db.query(AgentXApproval).one()
    ResolveApproval(db, gateway=gateway).execute(user, approval.id, "approved")

    follow_up = gateway.seen_messages[4]
    markers = _history_markers(follow_up)
    first_user = markers.index(("user", "Find the jobs"))
    first_read = markers.index(("assistant_tools", ("call_turn1_read",)))
    first_read_result = markers.index(("tool", "call_turn1_read"))
    first_reply = markers.index(("assistant", "First turn found the jobs."))
    second_user = markers.index(("user", "Find sales then update"))
    second_read = markers.index(("assistant_tools", ("call_turn2_read",)))
    second_read_result = markers.index(("tool", "call_turn2_read"))
    second_write = markers.index(("assistant_tools", ("call_turn2_write",)))
    second_write_result = markers.index(("tool", "call_turn2_write"))

    assert first_user < first_read < first_read_result < first_reply < second_user
    assert second_user < second_read < second_read_result < second_write < second_write_result
    assert first_read_result < second_user
    assert second_read > first_reply

    listed = [message.content for message in ListMessages(db).execute(user, channel.id)]
    assert listed.index("Find the jobs") < listed.index("First turn found the jobs.")
    assert listed.index("First turn found the jobs.") < listed.index("Find sales then update")
    assert listed.index("Find sales then update") < listed.index("Second turn finished the update.")
