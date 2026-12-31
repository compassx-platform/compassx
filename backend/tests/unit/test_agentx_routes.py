from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
from app.agentx.runtime.gateway import AgentXGateway
from app.ai_gateway.models.provider import AIModelEndpoint, AIProvider
from app.database import AccountBase, SystemBase, get_account_db, get_system_db
from app.workspace.middleware import WorkspaceContext

WS_A = "11111111-1111-1111-1111-111111111111"
ADMIN_ID = "aaaaaaaa-0000-0000-0000-000000000001"
OTHER_ID = "cccccccc-0000-0000-0000-000000000003"
MEMBER_ID = "bbbbbbbb-0000-0000-0000-000000000002"

AGENTX_TABLES = [
    AgentXProfile.__table__,
    AgentXChannel.__table__,
    AgentXMessage.__table__,
    AgentXTask.__table__,
    AgentXApproval.__table__,
    AgentXBrief.__table__,
    AgentXRoutine.__table__,
    AgentXMemory.__table__,
]


def _workspace(*, principal_id: str, role: str, is_account_admin: bool) -> WorkspaceContext:
    return WorkspaceContext(
        workspace_id=WS_A,
        workspace_slug="test-ws",
        workspace_name="Test Workspace",
        principal_id=principal_id,
        principal_role=role,
        is_account_admin=is_account_admin,
    )


def _system_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(bind=engine, tables=AGENTX_TABLES)
    factory = sessionmaker(bind=engine)
    return factory(), factory


def _account_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    AccountBase.metadata.create_all(bind=engine, tables=[AIProvider.__table__, AIModelEndpoint.__table__])
    factory = sessionmaker(bind=engine)
    db = factory()
    db.add(AIProvider(id=1, name="openai", provider_type="openai", workspace_id=None))
    db.commit()
    endpoint = AIModelEndpoint(
        name="ws-default",
        workspace_id=WS_A,
        provider_id=1,
        upstream_model_name="ws-default",
        is_active=True,
        is_default=True,
    )
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return db, endpoint, factory


def _client(system_db, account_db, workspace: WorkspaceContext | None, monkeypatch, system_factory, account_factory):
    from app.agentx.routes import router

    holder = SimpleNamespace(workspace=workspace)
    app = FastAPI()

    @app.middleware("http")
    async def _attach_workspace(request: Request, call_next):
        if holder.workspace is not None:
            request.state.workspace = holder.workspace
        return await call_next(request)

    def _system():
        yield system_db

    def _account():
        yield account_db

    monkeypatch.setattr("app.agentx.routes.open_system_session", system_factory)
    monkeypatch.setattr("app.agentx.routes.open_account_session", account_factory)
    app.dependency_overrides[get_system_db] = _system
    app.dependency_overrides[get_account_db] = _account
    app.include_router(router)
    return TestClient(app, raise_server_exceptions=True), holder


@pytest.fixture
def dbs():
    system_db, system_factory = _system_db()
    account_db, endpoint, account_factory = _account_db()
    try:
        yield system_db, account_db, endpoint, system_factory, account_factory
    finally:
        system_db.close()
        account_db.close()


def _admin_client(dbs, monkeypatch, principal_id=ADMIN_ID):
    system_db, account_db, endpoint, system_factory, account_factory = dbs
    admin = _workspace(principal_id=principal_id, role="workspace_admin", is_account_admin=True)
    client, holder = _client(
        system_db,
        account_db,
        workspace=admin,
        monkeypatch=monkeypatch,
        system_factory=system_factory,
        account_factory=account_factory,
    )
    return client, holder, endpoint


def test_main_includes_agentx_router():
    main_app = None
    try:
        from app.main import app as imported_app

        main_app = imported_app
    except Exception:
        main_app = None
    if main_app is not None:
        paths = [getattr(route, "path", "") or "" for route in main_app.routes]
        assert any(path.startswith("/api/v1/agentx") for path in paths)
        return
    main_py = Path(__file__).resolve().parents[2] / "app" / "main.py"
    text = main_py.read_text(encoding="utf-8")
    assert "from app.agentx.routes import router as agentx_router" in text
    assert "app.include_router(agentx_router)" in text


def test_get_profile_without_workspace_auth_is_401(dbs, monkeypatch):
    system_db, account_db, _endpoint, system_factory, account_factory = dbs
    client, _holder = _client(
        system_db,
        account_db,
        workspace=None,
        monkeypatch=monkeypatch,
        system_factory=system_factory,
        account_factory=account_factory,
    )
    response = client.get("/api/v1/agentx/profile")
    assert response.status_code == 401


def test_member_get_profile_is_403(dbs, monkeypatch):
    system_db, account_db, _endpoint, system_factory, account_factory = dbs
    member = _workspace(principal_id=MEMBER_ID, role="workspace_member", is_account_admin=False)
    client, _holder = _client(
        system_db,
        account_db,
        workspace=member,
        monkeypatch=monkeypatch,
        system_factory=system_factory,
        account_factory=account_factory,
    )
    response = client.get("/api/v1/agentx/profile")
    assert response.status_code == 403
    assert response.json()["detail"] == "AgentX is available to workspace admins and developers."


def test_admin_get_profile_creates_profile(dbs, monkeypatch):
    client, _holder, endpoint = _admin_client(dbs, monkeypatch)
    system_db = dbs[0]
    response = client.get("/api/v1/agentx/profile")
    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == ADMIN_ID
    assert body["workspace_id"] == WS_A
    assert body["brief_time"] == "08:00"
    assert body["model_endpoint_id"] == endpoint.id
    system_db.expire_all()
    stored = system_db.query(AgentXProfile).filter_by(user_id=ADMIN_ID, workspace_id=WS_A).one()
    assert stored.id == body["id"]
    channel = system_db.query(AgentXChannel).filter_by(profile_id=stored.id, kind="main").one()
    assert channel.name == "Thread"
    again = client.get("/api/v1/agentx/profile")
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]


def test_patch_profile_unset_fields_stay_unchanged(dbs, monkeypatch):
    client, _holder, endpoint = _admin_client(dbs, monkeypatch)
    created = client.get("/api/v1/agentx/profile").json()
    response = client.patch("/api/v1/agentx/profile", json={"paused": True})
    assert response.status_code == 200
    body = response.json()
    assert body["paused"] is True
    assert body["brief_time"] == "08:00"
    assert body["model_endpoint_id"] == endpoint.id
    assert body["id"] == created["id"]


def test_get_models_lists_workspace_gateway_models(dbs, monkeypatch):
    client, _holder, endpoint = _admin_client(dbs, monkeypatch)
    response = client.get("/api/v1/agentx/models")
    assert response.status_code == 200
    rows = response.json()
    assert {"id": endpoint.id, "name": "ws-default", "is_default": True} in rows


def test_user_cannot_read_another_users_channel_messages(dbs, monkeypatch):
    client, holder, _endpoint = _admin_client(dbs, monkeypatch)
    client.get("/api/v1/agentx/profile")
    holder.workspace = _workspace(principal_id=OTHER_ID, role="workspace_admin", is_account_admin=True)
    other_profile = client.get("/api/v1/agentx/profile")
    assert other_profile.status_code == 200
    other_channel_id = client.get("/api/v1/agentx/channels").json()[0]["id"]
    holder.workspace = _workspace(principal_id=ADMIN_ID, role="workspace_admin", is_account_admin=True)
    response = client.get(f"/api/v1/agentx/channels/{other_channel_id}/messages")
    assert response.status_code == 404
    assert response.json()["detail"] == "channel not found"


def test_empty_message_is_400(dbs, monkeypatch):
    client, _holder, _endpoint = _admin_client(dbs, monkeypatch)
    client.get("/api/v1/agentx/profile")
    channel_id = client.get("/api/v1/agentx/channels").json()[0]["id"]
    response = client.post(f"/api/v1/agentx/channels/{channel_id}/messages", json={"content": "   "})
    assert response.status_code == 400
    assert response.json()["detail"] == "Message is empty."


def test_missing_channel_messages_are_404(dbs, monkeypatch):
    client, _holder, _endpoint = _admin_client(dbs, monkeypatch)
    client.get("/api/v1/agentx/profile")
    missing = "axc_missingchannel"
    listed = client.get(f"/api/v1/agentx/channels/{missing}/messages")
    assert listed.status_code == 404
    assert listed.json()["detail"] == "channel not found"
    posted = client.post(f"/api/v1/agentx/channels/{missing}/messages", json={"content": "Hello"})
    assert posted.status_code == 404
    assert posted.json()["detail"] == "channel not found"


def test_post_channel_message_streams_event_stream(dbs, monkeypatch):
    client, _holder, _endpoint = _admin_client(dbs, monkeypatch)

    def fake_complete(self, model_endpoint_id, messages, tools):
        return {"content": "Here is a draft.", "tool_calls": []}

    monkeypatch.setattr(AgentXGateway, "complete", fake_complete)
    profile = client.get("/api/v1/agentx/profile")
    assert profile.status_code == 200
    channels = client.get("/api/v1/agentx/channels")
    assert channels.status_code == 200
    channel_id = channels.json()[0]["id"]
    response = client.post(
        f"/api/v1/agentx/channels/{channel_id}/messages",
        json={"content": "Summarize failed jobs"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "data:" in response.text
    assert "Here is a draft." in response.text


def test_sse_error_after_first_event_is_streamed(dbs, monkeypatch):
    client, _holder, _endpoint = _admin_client(dbs, monkeypatch)

    def boom(*_args, **_kwargs):
        yield {"type": "user", "id": "axm_test", "content": "hello"}
        raise RuntimeError("stream exploded")

    monkeypatch.setattr("app.agentx.routes.run_turn", boom)
    client.get("/api/v1/agentx/profile")
    channel_id = client.get("/api/v1/agentx/channels").json()[0]["id"]
    response = client.post(
        f"/api/v1/agentx/channels/{channel_id}/messages",
        json={"content": "hello"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert "hello" in response.text
    assert "stream exploded" in response.text
    assert '"type": "error"' in response.text


def test_connector_tool_path_returns_501(dbs, monkeypatch):
    client, _holder, _endpoint = _admin_client(dbs, monkeypatch)
    client.get("/api/v1/agentx/profile")
    response = client.post("/api/v1/agentx/connectors/gmail/list_signals")
    assert response.status_code == 501
    assert response.json()["detail"] == "Connected apps are not available in AgentX yet."
