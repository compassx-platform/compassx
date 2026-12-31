from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.channels.application.create_channel import CreateChannel
from app.agentx.channels.application.list_channels import ListChannels
from app.agentx.channels.application.list_messages import ListMessages
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXMemory, AgentXMessage, AgentXProfile, AgentXTask
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.runtime.turn import run_turn

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
OTHER = {"id": "u2", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
MEMBER = {"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"}


def _db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__, AgentXChannel.__table__, AgentXMessage.__table__])
    return sessionmaker(bind=engine)()


def test_user_cannot_read_another_users_channel():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__, AgentXChannel.__table__, AgentXMessage.__table__])
    db = sessionmaker(bind=engine)()
    user_a = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
    user_b = {"id": "u2", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
    GetProfile(db).execute(user_a, default_model_endpoint_id=1)
    profile_b = GetProfile(db).execute(user_b, default_model_endpoint_id=1)
    channel_b = db.query(AgentXChannel).filter_by(profile_id=profile_b.id, kind="main").one()
    with pytest.raises(HTTPException) as exc:
        ListMessages(db).execute(user_a, channel_b.id)
    assert exc.value.status_code == 404


def test_list_channels_returns_caller_channels_main_first():
    db = _db()
    GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    GetProfile(db).execute(OTHER, default_model_endpoint_id=1)
    topic = CreateChannel(db).execute(ADMIN, name="Failed jobs")
    main = db.query(AgentXChannel).filter_by(user_id="u1", kind="main").one()
    topic.created_at = main.created_at - timedelta(seconds=5)
    db.commit()
    channels = ListChannels(db).execute(ADMIN)
    assert [channel.id for channel in channels][0] == main.id
    assert channels[0].kind == "main"
    assert channels[0].name == "Thread"
    assert topic.id in {channel.id for channel in channels}
    assert all(channel.user_id == "u1" for channel in channels)
    other_ids = {channel.id for channel in ListChannels(db).execute(OTHER)}
    assert topic.id not in other_ids


def test_create_channel_inserts_topic_for_caller():
    db = _db()
    channel = CreateChannel(db).execute(ADMIN, name="Failed jobs")
    assert channel.kind == "topic"
    assert channel.name == "Failed jobs"
    assert channel.user_id == "u1"
    assert channel.workspace_id == "w1"
    stored = db.query(AgentXChannel).filter_by(id=channel.id).one()
    assert stored.kind == "topic"
    assert stored.user_id == "u1"
    profile = db.query(AgentXProfile).filter_by(user_id="u1", workspace_id="w1").one()
    assert stored.profile_id == profile.id
    main = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    assert main.name == "Thread"


def test_list_messages_returns_owned_channel_oldest_first():
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    now = datetime.now(timezone.utc)
    later = AgentXMessage(
        id=new_id("axm"),
        workspace_id="w1",
        user_id="u1",
        channel_id=channel.id,
        role="assistant",
        content="second",
        created_at=now + timedelta(seconds=2),
    )
    earlier = AgentXMessage(
        id=new_id("axm"),
        workspace_id="w1",
        user_id="u1",
        channel_id=channel.id,
        role="user",
        content="first",
        created_at=now,
    )
    db.add_all([later, earlier])
    db.commit()
    messages = ListMessages(db).execute(ADMIN, channel.id)
    assert [message.content for message in messages] == ["first", "second"]


class _ListOrderGateway:
    def __init__(self):
        self.calls = 0

    def complete(self, model_endpoint_id, messages, tools):
        self.calls += 1
        if self.calls == 1:
            return {"content": "First reply.", "tool_calls": []}
        return {"content": "Second reply.", "tool_calls": []}


def test_list_messages_keeps_later_user_message_after_prior_assistant():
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
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    gateway = _ListOrderGateway()
    list(run_turn(db, ADMIN, channel.id, "First question", gateway=gateway))
    list(run_turn(db, ADMIN, channel.id, "Second question", gateway=gateway))
    messages = ListMessages(db).execute(ADMIN, channel.id)
    assert [message.content for message in messages] == [
        "First question",
        "First reply.",
        "Second question",
        "Second reply.",
    ]
    created = [message.created_at for message in messages]
    assert created == sorted(created)
    assert len(created) == len(set(created))


def test_create_channel_rejects_blank_name():
    db = _db()
    for name in ("", "   ", "\n\t"):
        with pytest.raises(HTTPException) as exc:
            CreateChannel(db).execute(ADMIN, name=name)
        assert exc.value.status_code == 400
    assert db.query(AgentXChannel).filter_by(kind="topic").count() == 0


def test_create_channel_strips_name_and_caps_length():
    db = _db()
    channel = CreateChannel(db).execute(ADMIN, name="  Failed jobs  ")
    assert channel.name == "Failed jobs"
    too_long = "x" * 256
    with pytest.raises(HTTPException) as exc:
        CreateChannel(db).execute(ADMIN, name=too_long)
    assert exc.value.status_code == 400
    assert db.query(AgentXChannel).filter_by(kind="topic").count() == 1
    max_name = "y" * 255
    stored = CreateChannel(db).execute(ADMIN, name=max_name)
    assert stored.name == max_name


def test_list_channels_before_profile_creates_thread():
    db = _db()
    assert db.query(AgentXProfile).count() == 0
    channels = ListChannels(db).execute(ADMIN)
    assert len(channels) == 1
    assert channels[0].kind == "main"
    assert channels[0].name == "Thread"
    assert channels[0].user_id == "u1"
    profile = db.query(AgentXProfile).filter_by(user_id="u1", workspace_id="w1").one()
    assert channels[0].profile_id == profile.id


def test_member_channel_operations_are_403():
    db = _db()
    GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(user_id="u1", kind="main").one()
    for call in (
        lambda: ListChannels(db).execute(MEMBER),
        lambda: CreateChannel(db).execute(MEMBER, name="Nope"),
        lambda: ListMessages(db).execute(MEMBER, channel.id),
    ):
        with pytest.raises(HTTPException) as exc:
            call()
        assert exc.value.status_code == 403
        assert exc.value.detail == "AgentX is available to workspace admins and developers."
