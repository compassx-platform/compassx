import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.errors import (
    empty_message,
    missing_object,
    model_unavailable,
    connectors_unavailable,
)
from app.agentx.ids import new_id
from app.agentx.models import AgentXProfile
from app.database import SystemBase


def test_new_id_prefix():
    value = new_id("axp")
    assert value.startswith("axp_")
    assert len(value) == 20


def test_member_cannot_use_agentx():
    with pytest.raises(HTTPException) as exc:
        require_agentx_user({"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_member"})
    assert exc.value.status_code == 403
    assert exc.value.detail == "AgentX is available to workspace admins and developers."


def test_developer_can_use_agentx():
    user = require_agentx_user({"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_developer"})
    assert user["id"] == "u1"


def test_account_admin_can_use_agentx():
    user = require_agentx_user({"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_member"})
    assert user["id"] == "u1"


def test_workspace_admin_can_use_agentx():
    user = require_agentx_user({"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "workspace_admin"})
    assert user["id"] == "u1"


def test_viewer_cannot_use_agentx():
    with pytest.raises(HTTPException) as exc:
        require_agentx_user({"id": "u1", "workspace_id": "w1", "is_account_admin": False, "workspace_role": "business_viewer"})
    assert exc.value.status_code == 403
    assert exc.value.detail == "AgentX is available to workspace admins and developers."


def test_error_helpers_use_spec_strings():
    with pytest.raises(HTTPException) as exc:
        model_unavailable()
    assert exc.value.status_code == 400
    assert exc.value.detail == "The selected AgentX model is not available."

    with pytest.raises(HTTPException) as exc:
        empty_message()
    assert exc.value.status_code == 400
    assert exc.value.detail == "Message is empty."

    with pytest.raises(HTTPException) as exc:
        connectors_unavailable()
    assert exc.value.status_code == 501
    assert exc.value.detail == "Connected apps are not available in AgentX yet."

    with pytest.raises(HTTPException) as exc:
        missing_object("channel")
    assert exc.value.status_code == 404
    assert "channel" in exc.value.detail


def _db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=[AgentXProfile.__table__])
    return sessionmaker(bind=engine)()


def test_load_owned_returns_row_for_owner():
    db = _db()
    user = {"id": "u1", "workspace_id": "w1"}
    profile = AgentXProfile(id=new_id("axp"), workspace_id="w1", user_id="u1")
    db.add(profile)
    db.commit()
    loaded = load_owned(db, AgentXProfile, profile.id, user)
    assert loaded.id == profile.id


def test_load_owned_hides_another_users_row():
    db = _db()
    owner = {"id": "u2", "workspace_id": "w1"}
    caller = {"id": "u1", "workspace_id": "w1"}
    profile = AgentXProfile(id=new_id("axp"), workspace_id="w1", user_id="u2")
    db.add(profile)
    db.commit()
    with pytest.raises(HTTPException) as exc:
        load_owned(db, AgentXProfile, profile.id, caller)
    assert exc.value.status_code == 404
    assert "profile" in exc.value.detail
    assert load_owned(db, AgentXProfile, profile.id, owner).id == profile.id


def test_load_owned_hides_another_workspace_row():
    db = _db()
    profile = AgentXProfile(id=new_id("axp"), workspace_id="w2", user_id="u1")
    db.add(profile)
    db.commit()
    with pytest.raises(HTTPException) as exc:
        load_owned(db, AgentXProfile, profile.id, {"id": "u1", "workspace_id": "w1"})
    assert exc.value.status_code == 404
    assert "profile" in exc.value.detail
