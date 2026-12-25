"""Fixtures shared by the workspace ontology, metric, and ask tests."""

import pytest
from sqlalchemy import JSON, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import AccountBase as Base
from app.database import SystemBase
from app.ontology.context.models import (
    OntologyCertification,
    OntologyDomain,
    OntologyDomainAsset,
    OntologyFeedback,
    OntologyGrant,
    OntologyMetricView,
    OntologyPage,
    OntologyPageAsset,
)
from app.ontology.models.ontology import OntologyAssetOpen, OntologySnippet
from app.catalog.models import UnifiedCatalogPage, UnifiedCatalogPageAsset

CONTEXT_TABLES = [
    OntologyDomain.__table__,
    OntologyDomainAsset.__table__,
    OntologyPage.__table__,
    OntologyPageAsset.__table__,
    OntologyGrant.__table__,
    OntologyCertification.__table__,
    OntologyMetricView.__table__,
    OntologyFeedback.__table__,
    UnifiedCatalogPage.__table__,
    UnifiedCatalogPageAsset.__table__,
]

SNIPPET_TABLES = [
    OntologySnippet.__table__,
    OntologyAssetOpen.__table__,
]


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=CONTEXT_TABLES)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def account_db(db):
    Base.metadata.create_all(db.get_bind(), tables=SNIPPET_TABLES)
    yield db


@pytest.fixture
def system_db():
    from app.agent_runtime.models import AgentRuntimeSessionDB
    from app.ask.models import AskConversation, AskMessage

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _attach(dbapi_conn, _rec):
        dbapi_conn.execute("ATTACH DATABASE ':memory:' AS ai")

    result_col = AskMessage.__table__.c.result
    trace_col = AskMessage.__table__.c.trace
    orig_result, orig_trace = result_col.type, trace_col.type
    result_col.type = JSON()
    trace_col.type = JSON()
    try:
        SystemBase.metadata.create_all(
            engine,
            tables=[
                AskConversation.__table__,
                AskMessage.__table__,
                AgentRuntimeSessionDB.__table__,
            ],
        )
    finally:
        result_col.type = orig_result
        trace_col.type = orig_trace

    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def context_api(account_db, system_db):
    from types import SimpleNamespace

    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from app.database import get_account_db, get_system_db
    from app.governance.dependencies import Guard, current_workspace_id, get_guard
    from app.ontology.context.routes import router

    holder: SimpleNamespace = SimpleNamespace(workspace=None, guard_can=None)

    app = FastAPI()

    @app.middleware("http")
    async def _attach_workspace(request: Request, call_next):
        if holder.workspace is not None:
            request.state.workspace = holder.workspace
        return await call_next(request)

    def _account_db():
        yield account_db

    def _system_db():
        yield system_db

    def _workspace_id(request: Request) -> str:
        ctx = getattr(request.state, "workspace", None)
        return str(ctx.workspace_id)

    def _override_guard() -> Guard:
        class _StubGuard:
            def can(self, privilege, securable) -> bool:  # noqa: ANN001
                if holder.guard_can is None:
                    return False
                return bool(holder.guard_can(privilege, securable))

        return _StubGuard()  # type: ignore[return-value]

    app.dependency_overrides[get_account_db] = _account_db
    app.dependency_overrides[get_system_db] = _system_db
    app.dependency_overrides[current_workspace_id] = _workspace_id
    app.dependency_overrides[get_guard] = _override_guard
    app.include_router(router)

    client = TestClient(app)
    return client, holder
