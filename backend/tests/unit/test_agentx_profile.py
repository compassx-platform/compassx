import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agentx.models import AgentXChannel, AgentXProfile
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.profile.application.list_models import ListModels, default_model_endpoint_id
from app.agentx.profile.application.patch_profile import PatchProfile
from app.ai_gateway.models.provider import AIModelEndpoint, AIProvider
from app.database import AccountBase, SystemBase

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
MEMBER = {"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"}
WS_A = "11111111-1111-1111-1111-111111111111"
WS_B = "22222222-2222-2222-2222-222222222222"
WS_A_USER = {"id": "u1", "workspace_id": WS_A, "is_account_admin": True, "workspace_role": "workspace_admin"}


def _engine():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__, AgentXChannel.__table__])
    return engine


def _db():
    return sessionmaker(bind=_engine())()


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


def test_get_profile_creates_profile_and_main_channel():
    db = _db()
    user = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
    profile = GetProfile(db).execute(user, default_model_endpoint_id=7)
    assert profile.user_id == "u1"
    assert profile.brief_time == "08:00"
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    assert channel.name == "Thread"
    again = GetProfile(db).execute(user, default_model_endpoint_id=7)
    assert again.id == profile.id


def test_member_get_profile_is_403():
    db = _db()
    with pytest.raises(HTTPException) as exc:
        GetProfile(db).execute(MEMBER, default_model_endpoint_id=7)
    assert exc.value.status_code == 403
    assert exc.value.detail == "AgentX is available to workspace admins and developers."


def test_get_profile_recovers_from_concurrent_unique_conflict():
    engine = _engine()
    Session = sessionmaker(bind=engine)
    db_a = Session()
    db_b = Session()
    first = GetProfile(db_a).execute(ADMIN, default_model_endpoint_id=7)

    getter = GetProfile(db_b)
    real_load = getter._load_profile
    calls = {"n": 0}

    def miss_once(user):
        calls["n"] += 1
        if calls["n"] == 1:
            return None
        return real_load(user)

    getter._load_profile = miss_once
    recovered = getter.execute(ADMIN, default_model_endpoint_id=7)
    assert recovered.id == first.id
    channel = db_b.query(AgentXChannel).filter_by(profile_id=first.id, kind="main").one()
    assert channel.name == "Thread"
    assert db_b.query(AgentXProfile).count() == 1


def test_patch_profile_updates_settings():
    db = _db()
    account_db = _account_db()
    allowed = _endpoint(account_db, name="picked", workspace_id=None)
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=7)
    updated = PatchProfile(db, account_db).execute(
        ADMIN,
        model_endpoint_id=allowed.id,
        brief_time="09:30",
        timezone="Asia/Kolkata",
        check_in_interval_minutes=60,
        paused=True,
    )
    assert updated.id == profile.id
    assert updated.model_endpoint_id == allowed.id
    assert updated.brief_time == "09:30"
    assert updated.timezone == "Asia/Kolkata"
    assert updated.check_in_interval_minutes == 60
    assert updated.paused is True
    stored = db.query(AgentXProfile).filter_by(id=profile.id).one()
    assert stored.model_endpoint_id == allowed.id
    assert stored.brief_time == "09:30"
    assert stored.timezone == "Asia/Kolkata"
    assert stored.check_in_interval_minutes == 60
    assert stored.paused is True


def test_patch_profile_omitted_fields_stay_unchanged():
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=7)
    updated = PatchProfile(db).execute(ADMIN, paused=True)
    assert updated.paused is True
    assert updated.brief_time == "08:00"
    assert updated.model_endpoint_id == 7
    assert updated.check_in_interval_minutes == 180
    stored = db.query(AgentXProfile).filter_by(id=profile.id).one()
    assert stored.brief_time == "08:00"
    assert stored.paused is True


def test_patch_profile_rejects_unavailable_model():
    db = _db()
    account_db = _account_db()
    inactive = _endpoint(account_db, name="off", workspace_id=WS_A, is_active=False)
    other = _endpoint(account_db, name="other", workspace_id=WS_B)
    GetProfile(db).execute(WS_A_USER, default_model_endpoint_id=7)
    for bad_id in (inactive.id, other.id, 9999):
        with pytest.raises(HTTPException) as exc:
            PatchProfile(db, account_db).execute(WS_A_USER, model_endpoint_id=bad_id)
        assert exc.value.status_code == 400
        assert exc.value.detail == "The selected AgentX model is not available."
    stored = db.query(AgentXProfile).filter_by(user_id="u1", workspace_id=WS_A).one()
    assert stored.model_endpoint_id == 7


def test_patch_profile_rejects_invalid_settings():
    db = _db()
    GetProfile(db).execute(ADMIN, default_model_endpoint_id=7)
    patch = PatchProfile(db)
    cases = [
        {"brief_time": "9:30"},
        {"brief_time": "24:00"},
        {"brief_time": None},
        {"timezone": "Not/AZone"},
        {"check_in_interval_minutes": 0},
        {"check_in_interval_minutes": -5},
        {"check_in_interval_minutes": 10081},
        {"check_in_interval_minutes": None},
    ]
    for updates in cases:
        with pytest.raises(HTTPException) as exc:
            patch.execute(ADMIN, **updates)
        assert exc.value.status_code == 400
    stored = db.query(AgentXProfile).filter_by(user_id="u1", workspace_id="w1").one()
    assert stored.brief_time == "08:00"
    assert stored.check_in_interval_minutes == 180
    assert stored.timezone is None


def test_patch_profile_accepts_empty_timezone():
    db = _db()
    GetProfile(db).execute(ADMIN, default_model_endpoint_id=7)
    updated = PatchProfile(db).execute(ADMIN, timezone="")
    assert updated.timezone == ""


def test_list_models_returns_active_workspace_and_global_endpoints():
    db = _account_db()
    workspace_default = _endpoint(db, name="ws-default", workspace_id=WS_A, is_default=True)
    workspace_other = _endpoint(db, name="ws-other", workspace_id=WS_A)
    global_row = _endpoint(db, name="global-chat", workspace_id=None)
    _endpoint(db, name="inactive", workspace_id=WS_A, is_active=False)
    _endpoint(db, name="other-ws", workspace_id=WS_B)
    rows = ListModels(db).execute(WS_A_USER)
    by_id = {row["id"]: row for row in rows}
    assert set(by_id) == {workspace_default.id, workspace_other.id, global_row.id}
    assert by_id[workspace_default.id] == {"id": workspace_default.id, "name": "ws-default", "is_default": True}
    assert by_id[workspace_other.id]["name"] == "ws-other"
    assert by_id[global_row.id]["is_default"] is False
    assert all(set(row) == {"id", "name", "is_default"} for row in rows)


def test_default_model_prefers_workspace_default_over_global():
    db = _account_db()
    global_default = _endpoint(db, name="global-default", workspace_id=None, is_default=True)
    workspace_default = _endpoint(db, name="ws-default", workspace_id=WS_A, is_default=True)
    _endpoint(db, name="ws-other", workspace_id=WS_A)
    assert global_default.id < workspace_default.id
    assert default_model_endpoint_id(db, WS_A_USER) == workspace_default.id


def test_default_model_falls_back_to_global_then_first_active():
    db = _account_db()
    first = _endpoint(db, name="first", workspace_id=WS_A)
    global_default = _endpoint(db, name="global-default", workspace_id=None, is_default=True)
    assert default_model_endpoint_id(db, WS_A_USER) == global_default.id

    db2 = _account_db()
    only_first = _endpoint(db2, name="only-first", workspace_id=WS_A)
    _endpoint(db2, name="second", workspace_id=None)
    assert default_model_endpoint_id(db2, WS_A_USER) == only_first.id
    assert first.name == "first"
