from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.channels.application.create_channel import CreateChannel
from app.agentx.models import (
    AgentXApproval,
    AgentXBrief,
    AgentXChannel,
    AgentXMemory,
    AgentXMessage,
    AgentXProfile,
    AgentXRoutine,
    AgentXTask,
)
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.routines.application.create_routine import CreateRoutine
from app.agentx.routines.application.delete_routine import DeleteRoutine
from app.agentx.routines.application.list_routines import ListRoutines
from app.agentx.routines.application.patch_routine import PatchRoutine
from app.agentx.routines.schedule import next_run_at
from app.agentx.runtime.turn import run_turn
from app.agentx.worker import _load_routines, tick

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER = {"id": "u2", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
MEMBER = {"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"}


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


class BoomGateway:
    def complete(self, model_endpoint_id, messages, tools):
        raise RuntimeError("gateway down")


def _as_utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _engine():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            AgentXProfile.__table__,
            AgentXChannel.__table__,
            AgentXMessage.__table__,
            AgentXTask.__table__,
            AgentXApproval.__table__,
            AgentXBrief.__table__,
            AgentXRoutine.__table__,
            AgentXMemory.__table__,
        ],
    )
    return engine


def _db():
    return sessionmaker(bind=_engine())()


def _setup(user=None):
    user = user or ADMIN
    db = _db()
    profile = GetProfile(db).execute(user, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    return db, user, profile, channel


def _quiet_background(profile, now):
    profile.brief_time = "23:00"
    profile.created_at = now
    profile.paused = False


def _account_db(user_id="u1", workspace_id="w1", role="workspace_admin", is_account_admin=False, email="ada@example.com"):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db = sessionmaker(bind=engine)()
    db.execute(text("CREATE TABLE um_users (id TEXT PRIMARY KEY, email TEXT NOT NULL, account_id TEXT)"))
    db.execute(
        text("CREATE TABLE principals (id TEXT PRIMARY KEY, email TEXT, is_account_admin INTEGER NOT NULL DEFAULT 0)")
    )
    db.execute(
        text(
            "CREATE TABLE workspace_memberships (workspace_id TEXT NOT NULL, principal_id TEXT NOT NULL, role TEXT NOT NULL)"
        )
    )
    db.execute(
        text(
            "CREATE TABLE um_account_role_assignments (principal_id TEXT NOT NULL, role_id TEXT NOT NULL, account_id TEXT)"
        )
    )
    db.execute(
        text("INSERT INTO um_users (id, email, account_id) VALUES (:id, :email, 'acct')"),
        {"id": user_id, "email": email},
    )
    db.execute(
        text("INSERT INTO principals (id, email, is_account_admin) VALUES (:id, :email, :admin)"),
        {"id": user_id, "email": email, "admin": 1 if is_account_admin else 0},
    )
    db.execute(
        text(
            "INSERT INTO workspace_memberships (workspace_id, principal_id, role) VALUES (:workspace_id, :user_id, :role)"
        ),
        {"workspace_id": workspace_id, "user_id": user_id, "role": role},
    )
    if is_account_admin:
        db.execute(
            text(
                "INSERT INTO um_account_role_assignments (principal_id, role_id, account_id) VALUES (:id, 'account_admin', 'acct')"
            ),
            {"id": user_id},
        )
    db.commit()
    return db


def test_create_routine_stores_next_run():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__, AgentXChannel.__table__, AgentXRoutine.__table__])
    db = sessionmaker(bind=engine)()
    user = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
    GetProfile(db).execute(user, default_model_endpoint_id=1)
    routine = CreateRoutine(db).execute(user, title="Failed jobs", instruction="summarize failed jobs", schedule="0 8 * * 1-5")
    assert routine.enabled is True
    assert routine.next_run_at is not None
    stored = db.query(AgentXRoutine).filter_by(id=routine.id).one()
    assert stored.title == "Failed jobs"
    assert stored.instruction == "summarize failed jobs"
    assert stored.schedule == "0 8 * * 1-5"
    assert stored.user_id == "u1"
    assert stored.workspace_id == "w1"
    assert stored.id.startswith("axr_")


def test_cron_weekday_schedule_uses_next_matching_slot():
    db, user, _profile, _channel = _setup()
    now = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="0 8 * * 1-5",
        now=now,
    )
    assert _as_utc(routine.next_run_at) == datetime(2027, 1, 1, 8, 0, tzinfo=timezone.utc)


def test_cron_same_day_when_slot_is_still_ahead():
    db, user, _profile, _channel = _setup()
    now = datetime(2026, 12, 31, 7, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="0 8 * * 1-5",
        now=now,
    )
    assert _as_utc(routine.next_run_at) == datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)


def test_interval_text_sets_next_run():
    db, user, _profile, _channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now,
    )
    assert _as_utc(routine.next_run_at) == now + timedelta(minutes=30)


def test_hourly_interval_text_sets_next_run():
    db, user, _profile, _channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Check jobs",
        instruction="list failed jobs",
        schedule="every 3 hours",
        now=now,
    )
    assert _as_utc(routine.next_run_at) == now + timedelta(hours=3)


def test_invalid_schedule_is_400():
    db, user, _profile, _channel = _setup()
    with pytest.raises(HTTPException) as exc:
        CreateRoutine(db).execute(user, title="Failed jobs", instruction="summarize failed jobs", schedule="not a schedule")
    assert exc.value.status_code == 400
    assert db.query(AgentXRoutine).count() == 0


def test_member_cannot_create_routine():
    db, _user, _profile, _channel = _setup()
    with pytest.raises(HTTPException) as exc:
        CreateRoutine(db).execute(MEMBER, title="Failed jobs", instruction="summarize failed jobs", schedule="every 30 minutes")
    assert exc.value.status_code == 403


def test_create_routine_can_name_owned_channel():
    db, user, _profile, _channel = _setup()
    topic = CreateChannel(db).execute(user, name="Jobs")
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        channel_id=topic.id,
    )
    assert routine.channel_id == topic.id


def test_create_routine_rejects_another_users_channel():
    db, user, _profile, _channel = _setup()
    GetProfile(db).execute(OTHER, default_model_endpoint_id=1)
    other_channel = db.query(AgentXChannel).filter_by(user_id="u2", kind="main").one()
    with pytest.raises(HTTPException) as exc:
        CreateRoutine(db).execute(
            user,
            title="Failed jobs",
            instruction="summarize failed jobs",
            schedule="every 30 minutes",
            channel_id=other_channel.id,
        )
    assert exc.value.status_code == 404


def test_list_routines_returns_caller_rows_only():
    db, user, _profile, _channel = _setup()
    mine = CreateRoutine(db).execute(user, title="Mine", instruction="summarize failed jobs", schedule="every 30 minutes")
    GetProfile(db).execute(OTHER, default_model_endpoint_id=1)
    CreateRoutine(db).execute(OTHER, title="Theirs", instruction="summarize failed jobs", schedule="every 30 minutes")
    rows = ListRoutines(db).execute(user)
    assert [row.id for row in rows] == [mine.id]


def test_patch_routine_can_disable_and_reschedule():
    db, user, _profile, _channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now,
    )
    updated = PatchRoutine(db).execute(user, routine.id, enabled=False, schedule="every 3 hours", now=now)
    assert updated.enabled is False
    assert updated.schedule == "every 3 hours"
    assert _as_utc(updated.next_run_at) == now + timedelta(hours=3)


def test_delete_routine_removes_owned_row():
    db, user, _profile, _channel = _setup()
    routine = CreateRoutine(db).execute(user, title="Failed jobs", instruction="summarize failed jobs", schedule="every 30 minutes")
    DeleteRoutine(db).execute(user, routine.id)
    assert db.query(AgentXRoutine).filter_by(id=routine.id).one_or_none() is None


def test_user_cannot_patch_another_users_routine():
    db, user, _profile, _channel = _setup()
    GetProfile(db).execute(OTHER, default_model_endpoint_id=1)
    theirs = CreateRoutine(db).execute(OTHER, title="Theirs", instruction="summarize failed jobs", schedule="every 30 minutes")
    with pytest.raises(HTTPException) as exc:
        PatchRoutine(db).execute(user, theirs.id, enabled=False)
    assert exc.value.status_code == 404


def test_tick_runs_due_routine_on_main_thread():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    assert _as_utc(routine.next_run_at) <= now
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    messages = db.query(AgentXMessage).filter_by(channel_id=channel.id).order_by(AgentXMessage.created_at.asc()).all()
    assert any(message.role == "user" and message.content == "summarize failed jobs" for message in messages)
    assert any(message.role == "assistant" and "draft" in message.content for message in messages)
    db.refresh(routine)
    assert _as_utc(routine.last_run_at) == now
    assert _as_utc(routine.next_run_at) == now + timedelta(minutes=30)


def test_tick_runs_due_routine_on_named_channel():
    db, user, profile, main = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    topic = CreateChannel(db).execute(user, name="Jobs")
    CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        channel_id=topic.id,
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    topic_messages = db.query(AgentXMessage).filter_by(channel_id=topic.id).all()
    main_messages = db.query(AgentXMessage).filter_by(channel_id=main.id).all()
    assert any(message.role == "user" and message.content == "summarize failed jobs" for message in topic_messages)
    assert main_messages == []


def test_pause_skips_due_routines():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    profile.paused = True
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id).count() == 0
    db.refresh(routine)
    assert routine.last_run_at is None


def test_disabled_routine_is_skipped():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    PatchRoutine(db).execute(user, routine.id, enabled=False)
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id).count() == 0
    db.refresh(routine)
    assert routine.last_run_at is None


def test_routine_write_still_creates_approval():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    CreateRoutine(db).execute(
        user,
        title="Update catalog",
        instruction="update the sales asset",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=WriteToolGateway(), account_db=_account_db())
    approvals = db.query(AgentXApproval).all()
    assert len(approvals) == 1
    assert approvals[0].status == "pending"
    assert approvals[0].action == "catalog.update"
    assert approvals[0].user_id == "u1"
    task = db.query(AgentXTask).filter_by(id=approvals[0].task_id).one()
    assert task.status == "waiting"
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id, role="user").count() == 1


def test_tick_does_not_rerun_routine_before_next_run():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    first_count = db.query(AgentXMessage).filter_by(channel_id=channel.id).count()
    tick(db, now=now + timedelta(minutes=5), gateway=FakeGateway(), account_db=_account_db())
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id).count() == first_count


def test_cron_next_run_is_strictly_after_during_dst_fallback():
    after = datetime(2026, 11, 1, 6, 15, tzinfo=timezone.utc)
    nxt = next_run_at("0 8 * * *", after, "America/New_York")
    assert nxt > after
    assert nxt == datetime(2026, 11, 1, 13, 0, tzinfo=timezone.utc)


def test_cron_spring_forward_skips_nonexistent_local_time():
    after = datetime(2026, 3, 8, 6, 0, tzinfo=timezone.utc)
    nxt = next_run_at("30 2 * * *", after, "America/New_York")
    assert nxt > after
    local = nxt.astimezone(ZoneInfo("America/New_York"))
    assert (local.hour, local.minute) == (2, 30)
    assert local.date().isoformat() == "2026-03-09"
    assert nxt == datetime(2026, 3, 9, 6, 30, tzinfo=timezone.utc)


def test_cron_fallback_can_match_second_one_thirty():
    after = datetime(2026, 11, 1, 5, 45, tzinfo=timezone.utc)
    nxt = next_run_at("30 1 * * *", after, "America/New_York")
    assert nxt > after
    assert nxt == datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc)


def test_non_utc_timezone_sets_next_run():
    db, user, profile, _channel = _setup()
    profile.timezone = "Asia/Kolkata"
    db.commit()
    now = datetime(2026, 12, 31, 2, 0, tzinfo=timezone.utc)
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="0 8 * * 1-5",
        now=now,
    )
    assert _as_utc(routine.next_run_at) == datetime(2026, 12, 31, 2, 30, tzinfo=timezone.utc)


def test_impossible_cron_fails_fast():
    db, user, _profile, _channel = _setup()
    with pytest.raises(HTTPException) as exc:
        CreateRoutine(db).execute(user, title="Never", instruction="noop", schedule="0 0 31 2 *")
    assert exc.value.status_code == 400
    assert db.query(AgentXRoutine).count() == 0
    with pytest.raises(HTTPException) as direct:
        next_run_at("0 0 31 2 *", datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc))
    assert direct.value.status_code == 400


def test_failed_routine_turn_backs_off_and_posts_system_message():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=BoomGateway(), account_db=_account_db())
    db.refresh(routine)
    backoff = int(profile.check_in_interval_minutes or 15)
    assert _as_utc(routine.next_run_at) == now + timedelta(minutes=backoff)
    assert routine.last_run_at is None
    system = db.query(AgentXMessage).filter_by(channel_id=channel.id, role="system").all()
    assert system
    assert any(f"Routine failed [{routine.id}]:" in message.content for message in system)
    tick(db, now=now + timedelta(minutes=1), gateway=FakeGateway(), account_db=_account_db())
    db.refresh(routine)
    assert routine.last_run_at is None
    tick(db, now=now + timedelta(minutes=backoff), gateway=FakeGateway(), account_db=_account_db())
    db.refresh(routine)
    assert routine.last_run_at is not None
    assert any(
        message.role == "assistant" and "draft" in message.content
        for message in db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    )


def test_failed_ticks_one_minute_apart_do_not_duplicate_messages():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=BoomGateway(), account_db=_account_db())
    tick(db, now=now + timedelta(minutes=1), gateway=BoomGateway(), account_db=_account_db())
    messages = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    user_instructions = [message for message in messages if message.role == "user" and message.content == "summarize failed jobs"]
    failure_notes = [message for message in messages if message.role == "system" and "fail" in message.content.lower()]
    assert len(user_instructions) == 1
    assert len(failure_notes) == 1


def test_read_tool_error_with_assistant_reply_is_not_routine_failure(monkeypatch):
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Search catalog",
        instruction="search the catalog",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )

    class ReadThenReplyGateway:
        def __init__(self):
            self.calls = 0

        def complete(self, model_endpoint_id, messages, tools):
            self.calls += 1
            if self.calls == 1:
                return {
                    "content": "",
                    "tool_calls": [{"id": "call_1", "name": "catalog.search", "arguments": {"q": "sales"}}],
                }
            return {"content": "Search finished with a tool error.", "tool_calls": []}

    def boom_execute(name, arguments=None, **kwargs):
        raise RuntimeError("catalog unavailable")

    monkeypatch.setattr("app.agentx.runtime.tools.execute", boom_execute)
    tick(db, now=now, gateway=ReadThenReplyGateway(), account_db=_account_db())
    db.refresh(routine)
    assert routine.last_run_at is not None
    assert _as_utc(routine.next_run_at) == now + timedelta(minutes=30)
    messages = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    assert any(message.role == "assistant" and "Search finished" in message.content for message in messages)
    assert not any(message.role == "system" and "fail" in message.content.lower() for message in messages)


def test_missing_model_double_failure_posts_one_failure_note():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    profile.model_endpoint_id = None
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    backoff = int(profile.check_in_interval_minutes or 15)
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db())
    tick(db, now=now + timedelta(minutes=backoff), gateway=FakeGateway(), account_db=_account_db())
    messages = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    failure_notes = [
        message
        for message in messages
        if message.role == "system" and f"Routine failed [{routine.id}]:" in message.content
    ]
    user_instructions = [
        message for message in messages if message.role == "user" and message.content == "summarize failed jobs"
    ]
    assert len(failure_notes) == 1
    assert len(user_instructions) <= 1
    db.refresh(routine)
    assert routine.last_run_at is None


def test_user_chat_during_backoff_does_not_clear_open_failure():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    backoff = int(profile.check_in_interval_minutes or 15)
    tick(db, now=now, gateway=BoomGateway(), account_db=_account_db())
    list(run_turn(db, user, channel.id, "What happened?", gateway=FakeGateway()))
    tick(db, now=now + timedelta(minutes=backoff), gateway=BoomGateway(), account_db=_account_db())
    messages = db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    user_instructions = [
        message for message in messages if message.role == "user" and message.content == "summarize failed jobs"
    ]
    failure_notes = [
        message
        for message in messages
        if message.role == "system" and f"Routine failed [{routine.id}]:" in message.content
    ]
    assert any(message.role == "user" and message.content == "What happened?" for message in messages)
    assert any(message.role == "assistant" and "draft" in message.content for message in messages)
    assert len(user_instructions) == 1
    assert len(failure_notes) == 1
    db.refresh(routine)
    assert routine.last_run_at is None


def test_tick_skips_user_who_is_no_longer_admin_or_developer():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    routine = CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db(role="workspace_member"))
    assert db.query(AgentXMessage).filter_by(channel_id=channel.id).count() == 0
    db.refresh(routine)
    assert routine.last_run_at is None


def test_tick_runs_routine_for_workspace_developer():
    db, user, profile, channel = _setup()
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    _quiet_background(profile, now)
    db.commit()
    CreateRoutine(db).execute(
        user,
        title="Failed jobs",
        instruction="summarize failed jobs",
        schedule="every 30 minutes",
        now=now - timedelta(minutes=30),
    )
    tick(db, now=now, gateway=FakeGateway(), account_db=_account_db(role="workspace_developer"))
    assert any(
        message.role == "user" and message.content == "summarize failed jobs"
        for message in db.query(AgentXMessage).filter_by(channel_id=channel.id).all()
    )


def test_load_routines_returns_empty_when_table_missing():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__, AgentXChannel.__table__])
    db = sessionmaker(bind=engine)()
    assert _load_routines(db) == []


def test_load_routines_does_not_swallow_real_query_errors(monkeypatch):
    db, _user, _profile, _channel = _setup()

    def boom(*args, **kwargs):
        raise OperationalError("SELECT", {}, Exception("database is locked"))

    monkeypatch.setattr(db, "query", boom)
    with pytest.raises(OperationalError):
        _load_routines(db)
