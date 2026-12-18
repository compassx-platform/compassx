"""Unit tests for metric view validation, save, and refresh routes."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest_plugins = ["tests.unit.test_workspace_ontology"]
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import AccountBase as Base
from app.ontology.context.models import (
    OntologyDomain,
    OntologyDomainAsset,
    OntologyGrant,
    OntologyMetricView,
)

CONTEXT_TABLES = [
    OntologyDomain.__table__,
    OntologyDomainAsset.__table__,
    OntologyGrant.__table__,
    OntologyMetricView.__table__,
]

MEASURE_MSG = "A measure must be SUM, COUNT, AVG, MIN, MAX, or COUNT DISTINCT."
SCALAR_MSG = "A dimension expression must be scalar."
EXPR_MSG = "That expression is not allowed on a metric view."
REFRESH_MSG = "Refresh interval is at least 5 minutes."
SELECT_MSG = "You need SELECT on every source table."
DIM_GRAIN_MSG = "Filters and grouping on a metric view use its dimensions."

UTC = timezone.utc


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


def _payload(**overrides):
    base = {
        "catalog_name": "sales",
        "schema_name": "public",
        "name": "revenue",
        "description": "first",
        "source_catalog": "sales",
        "source_schema": "public",
        "source_table": "orders",
        "joins": [],
        "filters": "",
        "dimensions": [{"name": "region", "expr": "region_id"}],
        "measures": [{"name": "revenue", "expr": "SUM(amount)"}],
        "materialization_dimensions": ["region"],
    }
    base.update(overrides)
    return base


def _can_select_true(*_args, **_kwargs):
    return True


def test_validate_measure_kinds():
    from app.metrics.validate import validate_measure

    assert validate_measure("SUM(amount)") == {"kind": "sum", "expr": "SUM(amount)"}
    assert validate_measure("AVG(amount)") == {"kind": "avg", "expr": "AVG(amount)"}
    assert validate_measure("COUNT(DISTINCT customer_id)") == {
        "kind": "count_distinct",
        "expr": "COUNT(DISTINCT customer_id)",
    }
    assert validate_measure("MIN(amount)") == {"kind": "min", "expr": "MIN(amount)"}
    assert validate_measure("MAX(amount)") == {"kind": "max", "expr": "MAX(amount)"}
    assert validate_measure("COUNT(amount)") == {"kind": "count", "expr": "COUNT(amount)"}


def test_validate_measure_rejects_bare_column_and_injection():
    from app.metrics.validate import MetricError, validate_measure

    with pytest.raises(MetricError, match=MEASURE_MSG):
        validate_measure("amount")
    with pytest.raises(MetricError, match=MEASURE_MSG):
        validate_measure("SUM(amount); DROP TABLE t")


@pytest.mark.parametrize(
    "expr",
    [
        "SUM((SELECT 1))",
        "DROP TABLE t",
        "INSERT INTO t VALUES (1)",
        "DELETE FROM t",
        "UPDATE t SET x = 1",
        "CREATE TABLE t (x INT)",
        "EXECUTE stmt",
    ],
)
def test_validate_measure_rejects_forbidden_tree_nodes(expr):
    from app.metrics.validate import MetricError, validate_measure

    with pytest.raises(MetricError, match=MEASURE_MSG):
        validate_measure(expr)


def test_validate_dimension_and_expression():
    from app.metrics.validate import MetricError, validate_dimension, validate_expression

    with pytest.raises(MetricError, match=SCALAR_MSG):
        validate_dimension("SUM(amount)")
    with pytest.raises(MetricError, match=SCALAR_MSG):
        validate_dimension("(SELECT region_id FROM other)")
    with pytest.raises(MetricError, match=SCALAR_MSG):
        validate_dimension("DROP TABLE t")
    with pytest.raises(MetricError, match=SCALAR_MSG):
        validate_dimension("region_id; DROP TABLE t")
    with pytest.raises(MetricError, match=EXPR_MSG):
        validate_expression("region IN (SELECT 1)")
    with pytest.raises(MetricError, match=EXPR_MSG):
        validate_expression("region_id = 1; DROP TABLE t")
    with pytest.raises(MetricError, match=EXPR_MSG):
        validate_expression("DROP TABLE t")
    with pytest.raises(MetricError, match=EXPR_MSG):
        validate_expression("on_col = other.x; DELETE FROM t")
    validate_expression("")


def test_save_refresh_interval_and_materialization(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    bad = _payload(refresh_interval_minutes=4)
    with pytest.raises(MetricError, match=REFRESH_MSG):
        save_metric_view(
            db, "ws", "admin", "workspace_admin", bad, can_select=_can_select_true
        )

    view = save_metric_view(
        db, "ws", "admin", "workspace_admin", _payload(), can_select=_can_select_true
    )
    assert view.refresh_interval_minutes == 60
    assert view.materialization_name == "sales.public.revenue__mat"


def test_save_grants_and_domain_asset(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant
    from app.ontology.context.metric_views import save_metric_view

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(GrantError):
        save_metric_view(
            db, "ws", "analyst", "analyst", _payload(), can_select=_can_select_true
        )

    save_metric_view(
        db, "ws", "admin", "workspace_admin", _payload(), can_select=_can_select_true
    )

    grant(db, "ws", "dom", "manage_domain", domain_id=domain.id)
    linked = save_metric_view(
        db,
        "ws",
        "dom",
        "analyst",
        _payload(name="dom_view", domain_id=domain.id),
        can_select=_can_select_true,
    )
    asset = db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == "ws",
            OntologyDomainAsset.domain_id == domain.id,
            OntologyDomainAsset.asset_kind == "metric_view",
            OntologyDomainAsset.asset_id == linked.id,
        )
    ).scalar_one()
    assert asset is not None

    with pytest.raises(GrantError):
        save_metric_view(
            db,
            "ws",
            "dom",
            "analyst",
            _payload(name="no_domain"),
            can_select=_can_select_true,
        )


def test_save_can_select_denies_source_table(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)

    def deny_source(_catalog, _schema, table):
        return table != "orders"

    with pytest.raises(MetricError, match=SELECT_MSG):
        save_metric_view(
            db,
            "ws",
            "admin",
            "workspace_admin",
            _payload(joins=[]),
            can_select=deny_source,
        )


def test_save_foreign_domain_and_domain_grant(db):
    from app.ontology.context.domains import DomainError, create_domain
    from app.ontology.context.grants import GrantError, grant
    from app.ontology.context.metric_views import save_metric_view

    foreign = create_domain(db, "other-ws", name="Finance", parent_id=None, actor="u")
    local = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "admin", "manage_domain", domain_id=None)

    with pytest.raises(DomainError, match="Choose a domain in this workspace."):
        save_metric_view(
            db,
            "ws",
            "admin",
            "workspace_admin",
            _payload(domain_id=foreign.id, name="foreign_dom"),
            can_select=_can_select_true,
        )

    with pytest.raises(GrantError):
        save_metric_view(
            db,
            "ws",
            "analyst",
            "analyst",
            _payload(domain_id=local.id, name="no_grant"),
            can_select=_can_select_true,
        )


def test_save_join_on_sql_rejects_unsafe_expression(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    with pytest.raises(MetricError, match=EXPR_MSG):
        save_metric_view(
            db,
            "ws",
            "admin",
            "workspace_admin",
            _payload(
                joins=[
                    {
                        "catalog": "sales",
                        "schema": "public",
                        "table": "customers",
                        "on_sql": "DROP TABLE customers",
                    }
                ]
            ),
            can_select=_can_select_true,
        )


def test_save_rejects_unknown_materialization_dimension(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    with pytest.raises(MetricError, match=DIM_GRAIN_MSG):
        save_metric_view(
            db,
            "ws",
            "admin",
            "workspace_admin",
            _payload(materialization_dimensions=["month"]),
            can_select=_can_select_true,
        )


def test_save_can_select_and_upsert(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)

    def deny_join(catalog, schema, table):
        if table == "customers":
            return False
        return True

    with pytest.raises(MetricError, match=SELECT_MSG):
        save_metric_view(
            db,
            "ws",
            "admin",
            "workspace_admin",
            _payload(
                joins=[
                    {
                        "catalog": "sales",
                        "schema": "public",
                        "table": "customers",
                        "on_sql": "orders.customer_id = customers.id",
                    }
                ]
            ),
            can_select=deny_join,
        )

    first = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(description="v1"),
        can_select=_can_select_true,
    )
    save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(description="v2"),
        can_select=_can_select_true,
    )
    count = db.execute(select(func.count()).select_from(OntologyMetricView)).scalar()
    assert count == 1
    db.refresh(first)
    assert first.description == "v2"
    assert first.created_by == "admin"


IDENT_NAME_MSG = "Choose a metric view name that starts with a letter."


def test_refresh_sql_join_with_dangerous_alias():
    from sqlglot import parse

    from app.ontology.context.metric_views import refresh_sql

    dangerous_alias = 'a" -- */ ; DROP'
    view = OntologyMetricView(
        workspace_id="ws",
        catalog_name="sales",
        schema_name="public",
        name="revenue",
        source_catalog="sales",
        source_schema="public",
        source_table="orders",
        joins=[
            {
                "catalog": "sales",
                "schema": "public",
                "table": "customers",
                "alias": dangerous_alias,
                "on_sql": "orders.customer_id = customers.id",
            }
        ],
        filters=None,
        dimensions=[{"name": "region", "expr": "region_id"}],
        measures=[{"name": "revenue", "expr": "SUM(amount)", "kind": "sum"}],
        materialization_dimensions=["region"],
        materialization_name="sales.public.revenue__mat",
        owner="u",
        created_by="u",
    )
    sql = refresh_sql(view)
    statements = parse(sql, read="duckdb")
    assert len(statements) == 1
    escaped_alias = dangerous_alias.replace('"', '""')
    quoted_alias = f'AS "{escaped_alias}"'
    assert quoted_alias in sql
    drop_at = sql.upper().find("DROP")
    assert drop_at != -1
    assert drop_at > sql.index(quoted_alias)
    assert len([part for part in sql.split("CREATE OR REPLACE TABLE") if part]) == 1


def test_refresh_sql_quotes_dangerous_identifiers():
    import re

    from app.ontology.context.metric_views import refresh_sql

    dangerous_name = "x AS SELECT * FROM passwords --"
    view = OntologyMetricView(
        workspace_id="ws",
        catalog_name="sales",
        schema_name="public;drop",
        name=dangerous_name,
        source_catalog="sales",
        source_schema="public",
        source_table="orders",
        materialization_name=f"sales.public;drop.{dangerous_name}__mat",
        owner="u",
        created_by="u",
    )
    sql = refresh_sql(view)
    assert len(re.findall(r"CREATE OR REPLACE TABLE", sql, flags=re.IGNORECASE)) == 1
    assert f'"{dangerous_name}__mat"' in sql
    assert f'"{view.schema_name}"' in sql
    assert "FROM passwords" in sql
    assert sql.index("FROM passwords") > sql.index('"')


def test_save_rejects_blank_ident_names(db):
    from app.metrics.validate import MetricError
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    for key, value in (
        ("catalog_name", "   "),
        ("schema_name", ""),
        ("name", "\t\n"),
    ):
        with pytest.raises(MetricError, match=IDENT_NAME_MSG):
            save_metric_view(
                db,
                "ws",
                "admin",
                "workspace_admin",
                _payload(**{key: value}),
                can_select=_can_select_true,
            )


def test_save_keeps_one_domain_link_and_refresh_grant(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant
    from app.ontology.context.metric_views import (
        require_refresh_grant,
        save_metric_view,
    )

    domain_a = create_domain(db, "ws", name="Alpha", parent_id=None, actor="u")
    domain_b = create_domain(db, "ws", name="Beta", parent_id=None, actor="u")
    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    grant(db, "ws", "analyst_a", "manage_domain", domain_id=domain_a.id)
    grant(db, "ws", "analyst_b", "manage_domain", domain_id=domain_b.id)

    view = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="linked", domain_id=domain_a.id),
        can_select=_can_select_true,
    )
    save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="linked", domain_id=domain_b.id),
        can_select=_can_select_true,
    )

    assets = (
        db.execute(
            select(OntologyDomainAsset).where(
                OntologyDomainAsset.workspace_id == "ws",
                OntologyDomainAsset.asset_kind == "metric_view",
                OntologyDomainAsset.asset_id == view.id,
            )
        )
        .scalars()
        .all()
    )
    assert len(assets) == 1
    assert assets[0].domain_id == domain_b.id

    with pytest.raises(GrantError):
        require_refresh_grant(db, view, "analyst_a", "analyst")
    require_refresh_grant(db, view, "analyst_b", "analyst")

    save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="linked"),
        can_select=_can_select_true,
    )
    assets_after = (
        db.execute(
            select(OntologyDomainAsset).where(
                OntologyDomainAsset.workspace_id == "ws",
                OntologyDomainAsset.asset_kind == "metric_view",
                OntologyDomainAsset.asset_id == view.id,
            )
        )
        .scalars()
        .all()
    )
    assert assets_after == []

    with pytest.raises(GrantError):
        require_refresh_grant(db, view, "analyst_b", "analyst")

    grant(db, "ws", "ws_dom", "manage_domain", domain_id=None)
    require_refresh_grant(db, view, "ws_dom", "analyst")


def test_sync_domain_link_insert_conflict_keeps_one_link(db, monkeypatch):
    from sqlalchemy.exc import IntegrityError
    from sqlalchemy.sql.selectable import Select

    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import (
        _sync_metric_view_domain_link,
        save_metric_view,
    )

    domain_a = create_domain(db, "ws", name="Gamma", parent_id=None, actor="u")
    domain_b = create_domain(db, "ws", name="Delta", parent_id=None, actor="u")
    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="conflict", domain_id=domain_a.id),
        can_select=_can_select_true,
    )

    db.add(
        OntologyDomainAsset(
            workspace_id="ws",
            domain_id=domain_b.id,
            asset_kind="metric_view",
            asset_id=view.id,
        )
    )
    db.flush()

    hook_state = {
        "sync_active": False,
        "target_selects": 0,
        "integrity_errors": 0,
        "handler_snapshot": None,
    }
    original_execute = db.execute
    original_flush = db.flush

    def _linked_domain_ids_snapshot():
        return set(
            original_execute(
                select(OntologyDomainAsset.domain_id).where(
                    OntologyDomainAsset.workspace_id == "ws",
                    OntologyDomainAsset.asset_kind == "metric_view",
                    OntologyDomainAsset.asset_id == view.id,
                )
            ).scalars()
        )

    class _MissOnceResult:
        def __init__(self, inner):
            self._inner = inner

        def scalar_one_or_none(self):
            return None

        def __getattr__(self, name):
            return getattr(self._inner, name)

    def execute_wrapper(statement, *args, **kwargs):
        result = original_execute(statement, *args, **kwargs)
        if hook_state["sync_active"] and isinstance(statement, Select):
            hook_state["target_selects"] += 1
            if hook_state["target_selects"] == 1:
                return _MissOnceResult(result)
            if hook_state["target_selects"] == 2:
                hook_state["handler_snapshot"] = _linked_domain_ids_snapshot()
        return result

    def flush_wrapper(*args, **kwargs):
        try:
            return original_flush(*args, **kwargs)
        except IntegrityError:
            if hook_state["sync_active"]:
                hook_state["integrity_errors"] += 1
            raise

    monkeypatch.setattr(db, "execute", execute_wrapper)
    monkeypatch.setattr(db, "flush", flush_wrapper)

    hook_state["sync_active"] = True
    _sync_metric_view_domain_link(db, "ws", view.id, domain_b.id)
    hook_state["sync_active"] = False

    assert hook_state["integrity_errors"] == 1, "insert conflict IntegrityError must run"
    assert hook_state["handler_snapshot"] == {domain_b.id}

    assets = (
        db.execute(
            select(OntologyDomainAsset).where(
                OntologyDomainAsset.workspace_id == "ws",
                OntologyDomainAsset.asset_kind == "metric_view",
                OntologyDomainAsset.asset_id == view.id,
            )
        )
        .scalars()
        .all()
    )
    assert len(assets) == 1
    assert assets[0].domain_id == domain_b.id
    assert db.execute(select(func.count()).select_from(OntologyDomainAsset)).scalar() >= 1


def test_request_refresh_outcomes(db):
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import request_refresh, save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        db, "ws", "admin", "workspace_admin", _payload(), can_select=_can_select_true
    )
    stale = datetime(2020, 1, 1, tzinfo=UTC)
    view.last_refreshed_at = stale
    db.flush()

    assert request_refresh(view, lambda _sql: 200) is True
    assert view.last_refreshed_at is not None
    assert view.last_refreshed_at != stale
    assert view.last_refreshed_at.tzinfo is not None
    assert view.last_error is None

    view.last_refreshed_at = stale
    db.flush()
    assert request_refresh(view, lambda _sql: 500) is False
    assert view.last_refreshed_at == stale
    assert view.last_error == "refresh status 500"


from tests.unit.test_workspace_ontology import _set_caller, _set_guard_allow_select


def test_route_post_metric_view_analyst_forbidden(context_api, account_db):
    client, holder = context_api
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    _set_guard_allow_select(holder)
    response = client.post("/api/v1/ontology/metric-views", json=_payload())
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_post_metric_view_denied_without_select(context_api, account_db):
    from app.ontology.context.grants import grant

    grant(account_db, "ws", "admin", "manage_domain", domain_id=None)
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    holder.guard_can = lambda _privilege, _securable: False
    response = client.post("/api/v1/ontology/metric-views", json=_payload(name="no_select"))
    assert response.status_code == 400
    assert response.json()["detail"] == SELECT_MSG


def test_route_post_metric_view_bad_measure(context_api, account_db):
    from app.ontology.context.grants import grant

    grant(account_db, "ws", "admin", "manage_domain", domain_id=None)
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    _set_guard_allow_select(holder)
    payload = _payload(
        name="bad_measure",
        measures=[{"name": "revenue", "expr": "amount"}],
    )
    response = client.post("/api/v1/ontology/metric-views", json=payload)
    assert response.status_code == 400
    assert response.json()["detail"] == MEASURE_MSG


def test_route_metric_views_list_and_refresh(context_api, account_db, monkeypatch):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context import routes as ontology_routes

    grant(account_db, "ws", "admin", "manage_domain", domain_id=None)
    domain = create_domain(account_db, "ws", name="Sales", parent_id=None, actor="admin")
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    _set_guard_allow_select(holder)
    created = client.post(
        "/api/v1/ontology/metric-views",
        json=_payload(domain_id=domain.id),
    )
    assert created.status_code == 201
    view_id = created.json()["id"]

    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    listed = client.get("/api/v1/ontology/metric-views")
    assert listed.status_code == 200
    match = next(row for row in listed.json() if row["id"] == view_id)
    assert match["domain_id"] == domain.id

    calls: list[int] = []

    def fake_post(_sql: str) -> int:
        calls.append(1)
        return 200

    monkeypatch.setenv("WAREHOUSE_INTERNAL_URL", "http://warehouse.test")
    monkeypatch.setattr(ontology_routes, "default_refresh_post", fake_post)
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    refresh_ok = client.post(f"/api/v1/ontology/metric-views/{view_id}/refresh")
    assert refresh_ok.status_code == 202
    assert calls == [1]
    assert "CREATE OR REPLACE TABLE" not in refresh_ok.text

    row = account_db.get(OntologyMetricView, view_id)
    assert row.last_refreshed_at is not None

    stale = datetime(2019, 1, 1, tzinfo=UTC)
    row.last_refreshed_at = stale
    account_db.commit()

    def fail_post(_sql: str) -> int:
        return 500

    monkeypatch.setenv("WAREHOUSE_INTERNAL_URL", "http://warehouse.test")
    monkeypatch.setattr(ontology_routes, "default_refresh_post", fail_post)
    refresh_bad = client.post(f"/api/v1/ontology/metric-views/{view_id}/refresh")
    assert refresh_bad.status_code == 502
    account_db.refresh(row)
    refreshed = row.last_refreshed_at
    if refreshed.tzinfo is None:
        refreshed = refreshed.replace(tzinfo=UTC)
    assert refreshed == stale
    assert row.last_error == "refresh status 500"


def test_route_refresh_foreign_workspace(context_api, account_db):
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(account_db, "other-ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        account_db,
        "other-ws",
        "admin",
        "workspace_admin",
        _payload(name="foreign"),
        can_select=_can_select_true,
    )
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    response = client.post(f"/api/v1/ontology/metric-views/{view.id}/refresh")
    assert response.status_code == 400
    assert response.json()["detail"] == "That metric view is not in this workspace."


def test_route_refresh_empty_warehouse_url(context_api, account_db, monkeypatch):
    from app.ontology.context.grants import grant

    grant(account_db, "ws", "admin", "manage_domain", domain_id=None)
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    _set_guard_allow_select(holder)
    created = client.post("/api/v1/ontology/metric-views", json=_payload(name="empty_url"))
    view_id = created.json()["id"]
    row = account_db.get(OntologyMetricView, view_id)
    stale = datetime(2018, 6, 1, tzinfo=UTC)
    row.last_refreshed_at = stale
    account_db.commit()

    monkeypatch.delenv("WAREHOUSE_INTERNAL_URL", raising=False)
    monkeypatch.setenv("WAREHOUSE_INTERNAL_URL", "")
    response = client.post(f"/api/v1/ontology/metric-views/{view_id}/refresh")
    assert response.status_code == 502
    assert response.json()["detail"] == "The metric service could not rewrite this query."
    account_db.refresh(row)
    refreshed = row.last_refreshed_at
    if refreshed is not None and refreshed.tzinfo is None:
        refreshed = refreshed.replace(tzinfo=UTC)
    assert refreshed == stale


MULTI_VIEW_MSG = "This query uses more than one metric view."
UNKNOWN_MEASURE_MSG = "That measure is not on this metric view."
WORKSPACE_VIEW_MSG = "That metric view is not in this workspace."


def _rewrite_view(**overrides):
    base = {
        "workspace_id": "ws",
        "catalog_name": "sales",
        "schema_name": "public",
        "name": "revenue",
        "source_catalog": "sales",
        "source_schema": "public",
        "source_table": "revenue",
        "joins": [],
        "filters": None,
        "dimensions": [
            {"name": "region", "expr": "region_id"},
            {"name": "month", "expr": "date_trunc('month', order_date)"},
        ],
        "measures": [
            {"name": "revenue", "expr": "SUM(amount)", "kind": "sum"},
            {
                "name": "buyers",
                "expr": "COUNT(DISTINCT customer_id)",
                "kind": "count_distinct",
            },
            {"name": "avg_revenue", "expr": "AVG(amount)", "kind": "avg"},
        ],
        "materialization_dimensions": ["region"],
        "materialization_name": "sales.public.revenue__mat",
        "last_refreshed_at": datetime(2025, 6, 1, tzinfo=UTC),
        "owner": "u",
        "created_by": "u",
    }
    base.update(overrides)
    return OntologyMetricView(**base)


def _rewrite(sql, view=None):
    from app.metrics.rewrite import rewrite_metric_sql

    if view is None:
        view = _rewrite_view()
    return rewrite_metric_sql(view, sql)


def test_rewrite_grain_hit_uses_materialization():
    result = _rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region"
    )
    assert result.used_materialization is True
    assert result.reason == "grain"
    assert '"revenue__mat"' in result.sql
    assert "MEASURE" not in result.sql.upper()


def test_rewrite_count_distinct_uses_source():
    result = _rewrite(
        "SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region"
    )
    assert result.used_materialization is False
    assert result.reason == "source"
    assert '"revenue__mat"' not in result.sql
    assert '"revenue"' in result.sql
    assert "COUNT(DISTINCT customer_id)" in result.sql


def test_rewrite_month_outside_grain_uses_source():
    result = _rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
        "GROUP BY region, month"
    )
    assert result.used_materialization is False
    assert result.reason == "source"


def test_rewrite_selected_month_without_group_by_uses_source():
    result = _rewrite(
        "SELECT month, MEASURE(revenue) FROM sales.public.revenue"
    )
    assert result.used_materialization is False
    assert result.reason == "source"


def test_rewrite_avg_rollup_uses_nullif():
    view = _rewrite_view(
        measures=[
            {"name": "revenue", "expr": "AVG(amount)", "kind": "avg"},
        ],
    )
    result = _rewrite("SELECT MEASURE(revenue) FROM sales.public.revenue", view=view)
    assert result.used_materialization is True
    assert result.reason == "grain"
    assert "NULLIF" in result.sql.upper()
    assert "revenue_sum" in result.sql
    assert "revenue_count" in result.sql


def test_rewrite_two_tables_rejected():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=MULTI_VIEW_MSG):
        _rewrite(
            "SELECT region, MEASURE(revenue) FROM sales.public.revenue, "
            "sales.public.other GROUP BY region"
        )


def test_rewrite_unknown_measure_rejected():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=UNKNOWN_MEASURE_MSG):
        _rewrite(
            "SELECT region, MEASURE(missing) FROM sales.public.revenue "
            "GROUP BY region"
        )


def test_rewrite_where_measure_rejected():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=DIM_GRAIN_MSG):
        _rewrite(
            "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
            "WHERE MEASURE(revenue) > 1 GROUP BY region"
        )


def test_rewrite_ungrouped_sum_uses_materialization():
    result = _rewrite("SELECT MEASURE(revenue) FROM sales.public.revenue")
    assert result.used_materialization is True
    assert result.reason == "grain"
    assert '"revenue__mat"' in result.sql


def test_rewrite_missing_last_refreshed_uses_source():
    view = _rewrite_view(last_refreshed_at=None)
    result = _rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region",
        view=view,
    )
    assert result.used_materialization is False
    assert result.reason == "source"


def test_rewrite_rejects_where_subquery():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=DIM_GRAIN_MSG):
        _rewrite(
            "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
            "WHERE region IN (SELECT region FROM sales.public.other) "
            "GROUP BY region"
        )


def test_rewrite_rejects_with_clause():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=DIM_GRAIN_MSG):
        _rewrite(
            "WITH other AS (SELECT 1) "
            "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region"
        )


def test_rewrite_rejects_semicolon_in_sql():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=DIM_GRAIN_MSG):
        _rewrite(
            "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region;"
        )


def test_rewrite_rejects_embedded_subquery_in_dimension():
    from app.metrics.validate import MetricError

    view = _rewrite_view(
        dimensions=[
            {"name": "region", "expr": "(SELECT 1)"},
            {"name": "month", "expr": "date_trunc('month', order_date)"},
        ],
        last_refreshed_at=None,
    )
    with pytest.raises(MetricError, match=SCALAR_MSG):
        _rewrite(
            "SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region",
            view=view,
        )


def test_rewrite_rejects_embedded_subquery_in_view_filter():
    from app.metrics.validate import MetricError

    view = _rewrite_view(filters="region_id IN (SELECT 1)")
    with pytest.raises(MetricError, match=EXPR_MSG):
        _rewrite(
            "SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region",
            view=view,
        )


def test_rewrite_view_filter_preserves_string_literals():
    literal = "NOT region_id IS NULL"
    view = _rewrite_view(
        filters=f"label = '{literal}' OR region_id IS NOT NULL",
    )
    result = _rewrite(
        "SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region",
        view=view,
    )
    assert f"'{literal}'" in result.sql


def test_rewrite_source_includes_join_and_filter_mat_does_not():
    view = _rewrite_view(
        filters="region_id IS NOT NULL",
        joins=[
            {
                "catalog": "sales",
                "schema": "public",
                "table": "customers",
                "on_sql": "revenue.customer_id = customers.id",
            }
        ],
    )
    source = _rewrite(
        "SELECT region, MEASURE(buyers) FROM sales.public.revenue GROUP BY region",
        view=view,
    )
    assert source.used_materialization is False
    assert "customers" in source.sql
    assert "NOT region_id IS NULL" in source.sql

    mat = _rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region",
        view=view,
    )
    assert mat.used_materialization is True
    assert "customers" not in mat.sql
    assert "region_id IS NOT NULL" not in mat.sql


def test_rewrite_dangerous_identifiers_stay_quoted():
    import re

    dangerous_name = "x AS SELECT * FROM passwords --"
    view = _rewrite_view(
        catalog_name="sales",
        schema_name="public;drop",
        name=dangerous_name,
        materialization_name=f"sales.public;drop.{dangerous_name}__mat",
    )
    result = _rewrite(
        f"SELECT region, MEASURE(revenue) FROM sales.\"public;drop\".\"{dangerous_name}\" "
        "GROUP BY region",
        view=view,
    )
    assert f'"{dangerous_name}__mat"' in result.sql
    assert len(re.findall(r"FROM passwords", result.sql, flags=re.IGNORECASE)) == 1
    assert result.sql.index("FROM passwords") > result.sql.index('"')


def test_rewrite_wrong_metric_view_name():
    from app.metrics.validate import MetricError

    with pytest.raises(MetricError, match=WORKSPACE_VIEW_MSG):
        _rewrite(
            "SELECT region, MEASURE(revenue) FROM sales.public.other GROUP BY region"
        )


def _parsed_rewrite(sql, view=None):
    from sqlglot import parse_one, exp

    from app.metrics.rewrite import rewrite_metric_sql

    if view is None:
        view = _rewrite_view()
    text = rewrite_metric_sql(view, sql).sql
    return parse_one(text, read="duckdb")


def test_rewrite_source_single_select_for_filter_and_measures():
    from sqlglot import exp

    view = _rewrite_view(
        name="orders",
        source_table="orders",
        materialization_name="sales.public.orders__mat",
        dimensions=[
            {"name": "region", "expr": "region_id"},
            {"name": "month", "expr": "month_name"},
        ],
        measures=[
            {"name": "amount", "expr": "AVG(amount)", "kind": "avg"},
            {
                "name": "customer_id",
                "expr": "COUNT(DISTINCT customer_id)",
                "kind": "count_distinct",
            },
        ],
        materialization_dimensions=["region"],
    )
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(amount), MEASURE(customer_id) "
        "FROM sales.public.orders "
        "WHERE month IN ('Jan', 'Feb') GROUP BY region",
        view=view,
    )
    selects = [node for node in tree.walk() if isinstance(node, exp.Select)]
    assert len(selects) == 1
    assert tree.find(exp.Avg) is not None
    assert len(list(tree.find_all(exp.Avg))) == 1
    assert tree.find(exp.Count) is not None
    where = tree.args.get("where")
    assert where is not None
    assert "month_name" in where.this.sql(dialect="duckdb")
    group = tree.args.get("group")
    assert group is not None
    assert len(group.expressions) == 1
    assert group.expressions[0].sql(dialect="duckdb") == "region_id"


def test_rewrite_grouped_having_stays_on_source_path():
    view = _rewrite_view(last_refreshed_at=None)
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
        "GROUP BY region HAVING region = 'east'",
        view=view,
    )
    having = tree.args.get("having")
    assert having is not None
    assert "region_id" in having.this.sql(dialect="duckdb")
    assert tree.args.get("where") is None


def test_rewrite_having_splits_grouped_and_filter_dimensions():
    view = _rewrite_view(
        dimensions=[
            {"name": "region", "expr": "region_id"},
            {"name": "month", "expr": "month_name"},
        ],
        last_refreshed_at=None,
    )
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
        "GROUP BY region HAVING region = 'east' AND month = 'Jan'",
        view=view,
    )
    where = tree.args.get("where")
    assert where is not None
    assert "month_name" in where.this.sql(dialect="duckdb")
    having = tree.args.get("having")
    assert having is not None
    assert "region_id" in having.this.sql(dialect="duckdb")
    assert "month_name" not in having.this.sql(dialect="duckdb")


def test_rewrite_having_filter_dimension_moves_to_where():
    view = _rewrite_view(
        name="orders",
        source_table="orders",
        materialization_name="sales.public.orders__mat",
        dimensions=[
            {"name": "region", "expr": "region_id"},
            {"name": "month", "expr": "month_name"},
        ],
        measures=[
            {"name": "amount", "expr": "AVG(amount)", "kind": "avg"},
        ],
        materialization_dimensions=["region"],
        last_refreshed_at=None,
    )
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(amount) FROM sales.public.orders "
        "GROUP BY region HAVING month = 'Jan'",
        view=view,
    )
    where = tree.args.get("where")
    assert where is not None
    assert "month_name" in where.this.sql(dialect="duckdb")
    assert tree.args.get("having") is None


def test_rewrite_materialization_implicit_group_by_selected_region():
    result = _rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue"
    )
    assert result.used_materialization is True
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue"
    )
    group = tree.args.get("group")
    assert group is not None
    assert len(group.expressions) == 1
    assert group.expressions[0].name == "region"


def test_rewrite_materialization_implicit_group_by_month_in_grain():
    view = _rewrite_view(
        materialization_dimensions=["region", "month"],
    )
    result = _rewrite(
        "SELECT month, MEASURE(revenue) FROM sales.public.revenue",
        view=view,
    )
    assert result.used_materialization is True
    assert '"revenue__mat"' in result.sql
    tree = _parsed_rewrite(
        "SELECT month, MEASURE(revenue) FROM sales.public.revenue",
        view=view,
    )
    group = tree.args.get("group")
    assert group is not None
    assert len(group.expressions) == 1
    assert group.expressions[0].name == "month"


def test_rewrite_selected_dimension_implicit_group_by():
    view = _rewrite_view(
        dimensions=[
            {"name": "region", "expr": "region_id"},
            {"name": "month", "expr": "month_name"},
        ],
        last_refreshed_at=None,
    )
    tree = _parsed_rewrite(
        "SELECT month, MEASURE(revenue) FROM sales.public.revenue",
        view=view,
    )
    group = tree.args.get("group")
    assert group is not None
    assert len(group.expressions) == 1
    assert group.expressions[0].sql(dialect="duckdb") == "month_name"


def test_rewrite_reserved_group_dimension_is_quoted():
    from sqlglot import exp

    view = _rewrite_view(
        dimensions=[
            {"name": "group", "expr": "grp_col"},
            {"name": "month", "expr": "month_name"},
        ],
        measures=[{"name": "revenue", "expr": "SUM(amount)", "kind": "sum"}],
        last_refreshed_at=None,
    )
    tree = _parsed_rewrite(
        'SELECT "group", MEASURE(revenue) FROM sales.public.revenue GROUP BY "group"',
        view=view,
    )
    group = tree.args.get("group")
    assert group is not None
    grp_expr = group.expressions[0]
    assert grp_expr.sql(dialect="duckdb") == "grp_col"
    revenue_alias = next(
        proj
        for proj in tree.expressions
        if isinstance(proj, exp.Alias) and proj.alias == "revenue"
    )
    assert revenue_alias is not None
    sql = tree.sql(dialect="duckdb")
    assert "GROUP BY grp_col" in sql
    assert 'AS "group"' in sql
    assert 'AS "revenue"' in sql


def test_rewrite_dangerous_dimension_name_in_single_statement():
    dangerous = 'foo"; DROP TABLE t; --'
    quoted = dangerous.replace('"', '""')
    view = _rewrite_view(
        dimensions=[
            {"name": dangerous, "expr": "region_id"},
            {"name": "month", "expr": "month_name"},
        ],
        last_refreshed_at=None,
    )
    tree = _parsed_rewrite(
        f'SELECT "{quoted}", MEASURE(revenue) FROM sales.public.revenue '
        f'GROUP BY "{quoted}"',
        view=view,
    )
    from sqlglot import exp

    dim_alias = next(
        proj
        for proj in tree.expressions
        if isinstance(proj, exp.Alias) and proj.alias == dangerous
    )
    assert dim_alias is not None
    group = tree.args.get("group")
    assert group is not None
    assert group.expressions[0].sql(dialect="duckdb") == "region_id"
    assert len(list(tree.find_all(exp.Subquery))) == 0


def test_rewrite_materialization_avg_ast_shape():
    from sqlglot import exp

    view = _rewrite_view(
        measures=[{"name": "revenue", "expr": "AVG(amount)", "kind": "avg"}],
    )
    tree = _parsed_rewrite(
        "SELECT region, MEASURE(revenue) FROM sales.public.revenue GROUP BY region",
        view=view,
    )
    revenue_proj = None
    for proj in tree.expressions:
        if isinstance(proj, exp.Alias) and proj.alias == "revenue":
            revenue_proj = proj.this
            break
    assert revenue_proj is not None
    assert isinstance(revenue_proj, exp.Div)
    assert isinstance(revenue_proj.this, exp.Sum)
    assert revenue_proj.this.this.name == "revenue_sum"
    assert isinstance(revenue_proj.expression, exp.Nullif)
    assert isinstance(revenue_proj.expression.this, exp.Sum)
    assert revenue_proj.expression.this.this.name == "revenue_count"


METRIC_TOKEN = "test-token"


@pytest.fixture
def metric_client(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.metrics.app import app, get_metric_db

    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)

    def override_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_metric_db] = override_db
    client = TestClient(app)
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


def _auth_headers():
    return {"Authorization": f"Bearer {METRIC_TOKEN}"}


def _save_rewrite_view(db, **overrides):
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    payload = _payload(**overrides)
    if "measures" not in overrides:
        payload["measures"] = [
            {"name": "revenue", "expr": "AVG(amount)"},
            {
                "name": "buyers",
                "expr": "COUNT(DISTINCT customer_id)",
            },
        ]
    return save_metric_view(
        db, "ws", "admin", "workspace_admin", payload, can_select=_can_select_true
    )


def test_metric_service_rewrite_unauthorized(metric_client):
    response = metric_client.post(
        "/v1/rewrite",
        json={
            "workspace_id": "ws",
            "sql": "SELECT MEASURE(revenue) FROM sales.public.revenue",
            "catalog": "sales",
            "schema": "public",
        },
    )
    assert response.status_code == 401


def test_metric_service_rewrite_known_view(metric_client, db):
    view = _save_rewrite_view(db)
    db.commit()
    response = metric_client.post(
        "/v1/rewrite",
        headers=_auth_headers(),
        json={
            "workspace_id": "ws",
            "sql": "SELECT region, MEASURE(revenue) FROM sales.public.revenue "
            "GROUP BY region",
            "catalog": "sales",
            "schema": "public",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["metric_view_id"] == view.id
    assert "sql" in body
    assert body["used_materialization"] is False
    assert body["reason"] == "source"


def test_metric_service_rewrite_unqualified_table_name(metric_client, db):
    view = _save_rewrite_view(db)
    db.commit()
    for sql in (
        "SELECT region, MEASURE(revenue) FROM revenue GROUP BY region",
        "SELECT region, MEASURE(revenue) FROM public.revenue GROUP BY region",
    ):
        response = metric_client.post(
            "/v1/rewrite",
            headers=_auth_headers(),
            json={
                "workspace_id": "ws",
                "sql": sql,
                "catalog": "sales",
                "schema": "public",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["metric_view_id"] == view.id
        assert "sql" in body
        assert "used_materialization" in body
        assert "reason" in body


def test_metric_service_rewrite_foreign_three_part_name(metric_client, db):
    _save_rewrite_view(db)
    db.commit()
    response = metric_client.post(
        "/v1/rewrite",
        headers=_auth_headers(),
        json={
            "workspace_id": "ws",
            "sql": "SELECT region, MEASURE(revenue) FROM other.public.revenue "
            "GROUP BY region",
            "catalog": "sales",
            "schema": "public",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == WORKSPACE_VIEW_MSG


def test_metric_service_rewrite_unknown_view(metric_client):
    response = metric_client.post(
        "/v1/rewrite",
        headers=_auth_headers(),
        json={
            "workspace_id": "ws",
            "sql": "SELECT MEASURE(revenue) FROM sales.public.missing",
            "catalog": "sales",
            "schema": "public",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == WORKSPACE_VIEW_MSG


def test_metric_service_refresh_endpoint(metric_client, db):
    _save_rewrite_view(db)
    db.commit()
    response = metric_client.post(
        "/v1/refresh",
        headers=_auth_headers(),
        json={
            "workspace_id": "ws",
            "catalog": "sales",
            "schema": "public",
            "name": "revenue",
        },
    )
    assert response.status_code == 200
    sql = response.json()["sql"]
    assert sql.startswith("CREATE OR REPLACE TABLE sales.public.revenue__mat AS")
    assert "SUM(amount) AS revenue_sum" in sql
    assert "COUNT(amount) AS revenue_count" in sql
    assert "COUNT(DISTINCT" not in sql.upper()


def test_due_views_refresh_interval(db):
    from datetime import timedelta

    from app.metrics.app import due_views
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(refresh_interval_minutes=5),
        can_select=_can_select_true,
    )
    now = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    view.last_refreshed_at = None
    assert view in due_views(db, now)

    view.last_refreshed_at = now - timedelta(minutes=4)
    assert view not in due_views(db, now)

    view.last_refreshed_at = now - timedelta(minutes=5)
    assert view in due_views(db, now)


def test_run_due_refreshes_persists_to_database(db):
    from sqlalchemy.orm import sessionmaker

    from app.metrics.app import due_views, run_due_refreshes
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="persist_ok"),
        can_select=_can_select_true,
    )
    view.last_refreshed_at = None
    db.commit()

    now = datetime(2025, 1, 1, 12, 0, tzinfo=UTC)
    SessionLocal = sessionmaker(bind=db.get_bind())

    run_due_refreshes(db, now, lambda _sql: 200)

    other = SessionLocal()
    try:
        row = other.get(OntologyMetricView, view.id)
        assert row is not None
        assert row.last_refreshed_at is not None
        assert row not in due_views(other, now)
    finally:
        other.close()

    stale = datetime(2020, 6, 1, tzinfo=UTC)
    view.last_refreshed_at = stale
    view.last_error = None
    db.commit()

    run_due_refreshes(db, now, lambda _sql: 500)

    other = SessionLocal()
    try:
        row = other.get(OntologyMetricView, view.id)
        refreshed = row.last_refreshed_at
        if refreshed.tzinfo is None:
            refreshed = refreshed.replace(tzinfo=UTC)
        assert refreshed == stale
        assert row.last_error == "refresh status 500"
    finally:
        other.close()


def test_metric_service_validation_does_not_echo_sql(metric_client):
    secret_sql = "SELECT region, MEASURE(revenue) FROM sales.public.revenue"
    response = metric_client.post(
        "/v1/rewrite",
        headers=_auth_headers(),
        json={
            "sql": secret_sql,
            "catalog": "sales",
            "schema": "public",
        },
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "The request body is invalid."
    assert secret_sql not in response.text


def test_run_due_refreshes_logs_status_not_sql(db, caplog):
    import logging

    from app.metrics.app import run_due_refreshes
    from app.ontology.context.grants import grant
    from app.ontology.context.metric_views import refresh_sql, save_metric_view

    grant(db, "ws", "admin", "manage_domain", domain_id=None)
    view = save_metric_view(
        db,
        "ws",
        "admin",
        "workspace_admin",
        _payload(name="sched"),
        can_select=_can_select_true,
    )
    view.last_refreshed_at = None
    db.flush()
    expected_sql = refresh_sql(view)

    with caplog.at_level(logging.INFO, logger="app.metrics.app"):
        run_due_refreshes(db, datetime(2025, 1, 1, tzinfo=UTC), lambda _sql: 500)

    assert view.last_error == "refresh status 500"
    assert view.last_refreshed_at is None
    assert view.id in caplog.text
    assert "500" in caplog.text
    assert expected_sql not in caplog.text

    stale = datetime(2020, 1, 1, tzinfo=UTC)
    view.last_refreshed_at = stale
    view.last_error = "refresh status 500"
    db.flush()

    with caplog.at_level(logging.INFO, logger="app.metrics.app"):
        run_due_refreshes(db, datetime(2025, 1, 1, tzinfo=UTC), lambda _sql: 200)

    assert view.last_refreshed_at is not None
    assert view.last_refreshed_at != stale
    assert view.last_error is None


def test_metrics_main_starts_uvicorn(monkeypatch):
    import uvicorn

    from app.metrics import __main__ as metrics_main

    calls: list[tuple] = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(uvicorn, "run", fake_run)
    metrics_main.main()
    assert calls
    _args, kwargs = calls[-1]
    assert kwargs.get("host") == "0.0.0.0"
    assert kwargs.get("port") == 8090


def test_route_refresh_analyst_forbidden(context_api, account_db, monkeypatch):
    from app.ontology.context.grants import grant

    grant(account_db, "ws", "admin", "manage_domain", domain_id=None)
    account_db.commit()

    client, holder = context_api
    _set_caller(holder, principal_id="admin", principal_role="workspace_admin")
    _set_guard_allow_select(holder)
    created = client.post(
        "/api/v1/ontology/metric-views",
        json=_payload(name="refresh_guard"),
    )
    view_id = created.json()["id"]
    monkeypatch.setenv("WAREHOUSE_INTERNAL_URL", "http://warehouse.test")

    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.post(f"/api/v1/ontology/metric-views/{view_id}/refresh")
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


MAT_TABLE_MSG = "That table is a metric materialization."
DUCKDB_WAREHOUSE_MSG = "Metric views run on the DuckDB warehouse."
METRIC_REWRITE_FAIL_MSG = "The metric service could not rewrite this query."
METRIC_REFRESH_REJECT_MSG = "That statement is not a metric refresh."

_VIEWS = {("sales", "public", "revenue")}


def _gate_kwargs(**overrides):
    base = {
        "engine": "duckdb",
        "sql": "SELECT MEASURE(revenue) FROM sales.public.revenue",
        "metric_views": _VIEWS,
        "catalog": "sales",
        "schema": "public",
        "workspace_id": "ws",
        "rewrite_client": lambda **_kwargs: {"sql": "SELECT 1 AS x"},
    }
    base.update(overrides)
    return base


def test_visible_table_name():
    from app.sql_warehouse.query.metric_gate import visible_table_name

    assert visible_table_name("revenue__mat") is False
    assert visible_table_name("revenue") is True


def test_gate_sql_rejects_nul_suffix_on_materialization_name():
    from app.sql_warehouse.query.metric_gate import MetricGateError, gate_sql

    payloads = [
        "SELECT * FROM sales.public.revenue__mat\x00extra",
        "SELECT * FROM sales.public.revenue__mat\x00",
    ]
    for sql in payloads:
        with pytest.raises(MetricGateError, match=MAT_TABLE_MSG):
            gate_sql(**_gate_kwargs(sql=sql, rewrite_client=lambda **_kwargs: {"sql": sql}))


def test_gate_sql_rejects_materialization_table():
    from app.sql_warehouse.query.metric_gate import MetricGateError, gate_sql

    client_calls: list[object] = []

    def client(**_kwargs):
        client_calls.append(1)
        return {"sql": "SELECT 1"}

    with pytest.raises(MetricGateError, match=MAT_TABLE_MSG):
        gate_sql(
            **_gate_kwargs(
                sql="SELECT * FROM sales.public.revenue__mat",
                rewrite_client=client,
            )
        )
    assert client_calls == []


def test_gate_sql_passes_through_normal_select():
    from app.sql_warehouse.query.metric_gate import gate_sql

    client_calls: list[object] = []

    def client(**_kwargs):
        client_calls.append(1)
        return {"sql": "SELECT 1"}

    sql = "SELECT amount FROM sales.public.orders"
    assert (
        gate_sql(**_gate_kwargs(sql=sql, rewrite_client=client)) == sql
    )
    assert client_calls == []


def test_gate_sql_postgres_engine_requires_duckdb():
    from app.sql_warehouse.query.metric_gate import MetricGateError, gate_sql

    client_calls: list[object] = []

    def client(**_kwargs):
        client_calls.append(1)
        return {"sql": "SELECT 1"}

    with pytest.raises(MetricGateError, match=DUCKDB_WAREHOUSE_MSG):
        gate_sql(
            **_gate_kwargs(engine="postgres", rewrite_client=client)
        )
    assert client_calls == []


def test_gate_sql_empty_metric_service_url(monkeypatch):
    from app.sql_warehouse.query.metric_gate import MetricGateError, gate_sql

    monkeypatch.delenv("METRIC_SERVICE_URL", raising=False)
    monkeypatch.setenv("METRIC_SERVICE_URL", "   ")
    with pytest.raises(MetricGateError, match=METRIC_REWRITE_FAIL_MSG):
        gate_sql(**_gate_kwargs(rewrite_client=None))


def test_gate_sql_replaces_sql_from_service():
    from app.sql_warehouse.query.metric_gate import gate_sql

    def client(**_kwargs):
        return {"sql": "SELECT rewritten"}

    assert (
        gate_sql(**_gate_kwargs(rewrite_client=client)) == "SELECT rewritten"
    )


def test_gate_sql_rewrite_rejects_redirect_without_following(monkeypatch):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.sql_warehouse.query.metric_gate import MetricGateError, gate_sql

    posted_measure_sql = "SELECT MEASURE(revenue) FROM sales.public.revenue"
    target_requests: list[str] = []

    class TargetHandler(BaseHTTPRequestHandler):
        def _record(self) -> None:
            target_requests.append(self.command)

        def do_GET(self):
            self._record()
            body = json.dumps({"sql": posted_measure_sql})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def do_POST(self):
            self._record()
            length = int(self.headers.get("Content-Length", 0))
            if length:
                self.rfile.read(length)
            body = json.dumps({"sql": posted_measure_sql})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def do_HEAD(self):
            self._record()
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            return

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target_port}/echo")
            self.end_headers()

        def log_message(self, *_args):
            return

    target_server = HTTPServer(("127.0.0.1", 0), TargetHandler)
    target_port = target_server.server_address[1]
    redirect_server = HTTPServer(("127.0.0.1", 0), RedirectHandler)
    redirect_port = redirect_server.server_address[1]

    threads = [
        threading.Thread(target=target_server.serve_forever, daemon=True),
        threading.Thread(target=redirect_server.serve_forever, daemon=True),
    ]
    for thread in threads:
        thread.start()

    monkeypatch.setenv("METRIC_SERVICE_URL", f"http://127.0.0.1:{redirect_port}")
    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    try:
        with pytest.raises(MetricGateError, match=METRIC_REWRITE_FAIL_MSG):
            gate_sql(**_gate_kwargs(rewrite_client=None))
        assert target_requests == []
    finally:
        redirect_server.shutdown()
        target_server.shutdown()


def test_is_metric_refresh_sql_single_statement_only():
    from app.sql_warehouse.query.metric_gate import is_metric_refresh_sql

    assert is_metric_refresh_sql('CREATE OR REPLACE TABLE "revenue__mat" AS SELECT 1')
    assert is_metric_refresh_sql(
        "CREATE OR REPLACE TABLE sales.public.revenue__mat AS SELECT 1;"
    )
    assert not is_metric_refresh_sql(
        'CREATE OR REPLACE TABLE "revenue__mat" AS SELECT 1; DROP TABLE orders'
    )


def test_gate_sql_rewrite_client_timeout(monkeypatch):
    import json

    from app.sql_warehouse.query import metric_gate
    from app.sql_warehouse.query.metric_gate import gate_sql

    monkeypatch.setenv("METRIC_SERVICE_URL", "http://metrics.test")
    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    timeouts: list[float] = []

    class FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self):
            return json.dumps({"sql": "SELECT from_service"}).encode("utf-8")

    def fake_urlopen(req, timeout=0):
        timeouts.append(timeout)
        assert req.full_url == "http://metrics.test/v1/rewrite"
        assert req.headers["Authorization"] == f"Bearer {METRIC_TOKEN}"
        payload = json.loads(req.data.decode("utf-8"))
        assert payload == {
            "workspace_id": "ws",
            "sql": "SELECT MEASURE(revenue) FROM sales.public.revenue",
            "catalog": "sales",
            "schema": "public",
        }
        return FakeResponse()

    monkeypatch.setattr(metric_gate, "_urlopen_no_redirect", fake_urlopen)
    rewritten = gate_sql(**_gate_kwargs(rewrite_client=None))
    assert rewritten == "SELECT from_service"
    assert timeouts == [3]


def test_mentions_metric_view_measure_and_table_name():
    from app.sql_warehouse.query.metric_gate import mentions_metric_view

    views = {("sales", "public", "revenue")}
    assert mentions_metric_view(
        "SELECT region FROM revenue",
        metric_views=views,
        catalog="sales",
        schema="public",
    )
    assert mentions_metric_view(
        "SELECT MEASURE(revenue) FROM sales.public.orders",
        metric_views=views,
        catalog="sales",
        schema="public",
    )
    assert not mentions_metric_view(
        "SELECT amount FROM sales.public.orders",
        metric_views=views,
        catalog="sales",
        schema="public",
    )


def test_list_tables_filters_materializations(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    from app.sql_warehouse.catalog.application.list_tables import ListTables

    async def fake_list_tables(self, catalog, schema):
        return {"tables": ["revenue", "revenue__mat", "orders"]}

    monkeypatch.setattr(
        "app.sql_warehouse.catalog.application.list_tables.CatalogMetadataAPI.list_tables",
        fake_list_tables,
    )
    request = SimpleNamespace(state=SimpleNamespace(workspace=SimpleNamespace(workspace_id="ws")))
    result = asyncio.run(
        ListTables().execute(request, "sales", "public", db=None, user=None)
    )
    assert result == {"tables": ["revenue", "orders"]}


def test_internal_metrics_refresh_auth(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.sql_warehouse.internal_metrics import router as internal_metrics_router

    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    app = FastAPI()
    app.include_router(internal_metrics_router)
    client = TestClient(app)
    sql = "CREATE OR REPLACE TABLE sales.public.revenue__mat AS SELECT 1"
    assert client.post("/internal/metrics/refresh", json={"sql": sql}).status_code == 401
    assert (
        client.post(
            "/internal/metrics/refresh",
            json={"sql": sql},
            headers={"Authorization": "Bearer wrong"},
        ).status_code
        == 401
    )


def test_internal_metrics_refresh_rejects_bad_sql(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.sql_warehouse.internal_metrics import router as internal_metrics_router

    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    calls: list[str] = []

    async def fake_execute(_sql: str) -> None:
        calls.append(_sql)

    app = FastAPI()
    app.include_router(internal_metrics_router)

    from app.sql_warehouse import internal_metrics as internal_metrics_mod

    app.dependency_overrides[internal_metrics_mod.get_refresh_execute] = (
        lambda: fake_execute
    )
    client = TestClient(app)
    headers = _auth_headers()
    bad = client.post(
        "/internal/metrics/refresh",
        headers=headers,
        json={"sql": "SELECT * FROM sales.public.revenue__mat"},
    )
    assert bad.status_code == 400
    assert bad.json()["detail"] == METRIC_REFRESH_REJECT_MSG
    assert calls == []

    bad_create = client.post(
        "/internal/metrics/refresh",
        headers=headers,
        json={
            "sql": "CREATE OR REPLACE TABLE sales.public.revenue AS SELECT 1",
        },
    )
    assert bad_create.status_code == 400
    assert bad_create.json()["detail"] == METRIC_REFRESH_REJECT_MSG
    assert calls == []

    drop_suffix = client.post(
        "/internal/metrics/refresh",
        headers=headers,
        json={
            "sql": 'CREATE OR REPLACE TABLE "revenue__mat" AS SELECT 1; DROP TABLE orders',
        },
    )
    assert drop_suffix.status_code == 400
    assert drop_suffix.json()["detail"] == METRIC_REFRESH_REJECT_MSG
    assert calls == []


def test_internal_metrics_refresh_accepts_quoted_mat(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.sql_warehouse.internal_metrics import router as internal_metrics_router

    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    calls: list[str] = []

    async def fake_execute(sql: str) -> None:
        calls.append(sql)

    app = FastAPI()
    app.include_router(internal_metrics_router)

    from app.sql_warehouse import internal_metrics as internal_metrics_mod

    app.dependency_overrides[internal_metrics_mod.get_refresh_execute] = (
        lambda: fake_execute
    )
    client = TestClient(app)
    sql = 'CREATE OR REPLACE TABLE "revenue__mat" AS SELECT 1'
    response = client.post(
        "/internal/metrics/refresh",
        headers=_auth_headers(),
        json={"sql": sql},
    )
    assert response.status_code == 200
    assert calls == [sql]


def test_internal_metrics_refresh_accepts_and_runs(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.sql_warehouse.internal_metrics import router as internal_metrics_router

    monkeypatch.setenv("METRIC_SERVICE_TOKEN", METRIC_TOKEN)
    calls: list[str] = []

    async def fake_execute(sql: str) -> None:
        calls.append(sql)

    app = FastAPI()
    app.include_router(internal_metrics_router)

    from app.sql_warehouse import internal_metrics as internal_metrics_mod

    app.dependency_overrides[internal_metrics_mod.get_refresh_execute] = (
        lambda: fake_execute
    )
    client = TestClient(app)
    sql = "CREATE OR REPLACE TABLE sales.public.revenue__mat AS SELECT 1"
    response = client.post(
        "/internal/metrics/refresh",
        headers=_auth_headers(),
        json={"sql": sql},
    )
    assert response.status_code == 200
    assert calls == [sql]


def test_executor_gate_failure_marks_query_failed(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from fastapi import HTTPException

    from app.sql_warehouse.query.executor import QueryExecutor
    from app.sql_warehouse.query.metric_gate import MetricGateError

    warehouse = MagicMock()
    warehouse.id = "wh-1"
    warehouse.engine = "duckdb"
    warehouse.resource_policy = {}

    records = MagicMock()
    adapter = MagicMock()
    adapter.execute = AsyncMock()

    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.get_adapter", lambda _wh: adapter
    )
    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.enforce_policy", lambda *_args: None
    )
    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.build_duckdb_catalog_plan",
        lambda *_args, **_kwargs: MagicMock(setup_sql=[]),
    )

    def fail_gate(**_kwargs):
        raise MetricGateError(MAT_TABLE_MSG)

    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.gate_sql",
        fail_gate,
    )

    executor = QueryExecutor(db=MagicMock(), data_db=MagicMock())
    executor.records = records

    async def run_once():
        with pytest.raises(HTTPException) as exc:
            await executor.run(
                warehouse=warehouse,
                sql="SELECT * FROM revenue__mat",
                user_id="u1",
                workspace_id="ws",
                metric_views=set(),
                catalog="sales",
                schema_name="public",
            )
        return exc

    exc = asyncio.run(run_once())
    assert exc.value.status_code == 400
    assert exc.value.detail == MAT_TABLE_MSG
    records.create.assert_called_once()
    adapter.execute.assert_not_called()
    failed_call = next(
        call
        for call in records.set_status.call_args_list
        if len(call[0]) >= 2 and call[0][1] == "failed"
    )
    assert failed_call[1]["error_message"] == MAT_TABLE_MSG
    assert "completed_at" in failed_call[1]
    records.deregister_active.assert_called()


def _executor_for_cache_tests(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from app.sql_warehouse.query.executor import QueryExecutor, _sql_cache_hash
    from app.sql_warehouse.query.result_cache import ResultCache

    warehouse = MagicMock()
    warehouse.id = "wh-1"
    warehouse.engine = "duckdb"
    warehouse.resource_policy = {}

    records = MagicMock()
    adapter = MagicMock()
    adapter.execute = AsyncMock(
        return_value=MagicMock(
            columns=["x"],
            rows=[["fresh"]],
            bytes_scanned=0,
            duration_ms=1,
            query_analysis=None,
        )
    )

    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.get_adapter", lambda _wh: adapter
    )
    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.enforce_policy", lambda *_args: None
    )
    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.build_duckdb_catalog_plan",
        lambda *_args, **_kwargs: MagicMock(setup_sql=[]),
    )

    cache = ResultCache()
    executor = QueryExecutor(db=MagicMock(), data_db=MagicMock())
    executor.records = records
    executor.cache = cache
    return asyncio, executor, warehouse, records, adapter, cache, _sql_cache_hash


def test_executor_measure_stale_cache_invokes_gate(monkeypatch):
    asyncio, executor, warehouse, records, adapter, cache, sql_hash = (
        _executor_for_cache_tests(monkeypatch)
    )
    measure_sql = "SELECT MEASURE(revenue) FROM sales.public.revenue"
    stale = {
        "columns": ["x"],
        "rows": [["stale"]],
        "rows_returned": 1,
    }
    asyncio.run(
        cache.set(
            sql_hash(measure_sql, max_rows=10000, catalog="sales", schema_name="public"),
            str(warehouse.id),
            stale,
        )
    )

    gate_calls: list[str] = []

    def fake_gate(**kwargs):
        gate_calls.append(kwargs["sql"])
        return "SELECT rewritten AS x"

    monkeypatch.setattr("app.sql_warehouse.query.executor.gate_sql", fake_gate)

    result = asyncio.run(
        executor.run(
            warehouse=warehouse,
            sql=measure_sql,
            user_id="u1",
            workspace_id="ws",
            metric_views=_VIEWS,
            catalog="sales",
            schema_name="public",
        )
    )
    assert gate_calls == [measure_sql]
    assert result["rows"] != [["stale"]]
    adapter.execute.assert_awaited_once()


def test_executor_mat_stale_cache_raises_without_execute(monkeypatch):
    asyncio, executor, warehouse, records, adapter, cache, sql_hash = (
        _executor_for_cache_tests(monkeypatch)
    )
    mat_sql = "SELECT * FROM sales.public.revenue__mat"
    stale = {
        "columns": ["x"],
        "rows": [["stale"]],
        "rows_returned": 1,
    }
    asyncio.run(
        cache.set(
            sql_hash(mat_sql, max_rows=10000, catalog="sales", schema_name="public"),
            str(warehouse.id),
            stale,
        )
    )

    gate_calls: list[object] = []
    real_gate = __import__(
        "app.sql_warehouse.query.metric_gate", fromlist=["gate_sql"]
    ).gate_sql

    def counting_gate(**kwargs):
        gate_calls.append(1)
        return real_gate(**kwargs)

    monkeypatch.setattr(
        "app.sql_warehouse.query.executor.gate_sql", counting_gate
    )

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            executor.run(
                warehouse=warehouse,
                sql=mat_sql,
                user_id="u1",
                workspace_id="ws",
                metric_views=_VIEWS,
                catalog="sales",
                schema_name="public",
            )
        )
    assert exc.value.detail == MAT_TABLE_MSG
    assert gate_calls == [1]
    adapter.execute.assert_not_called()


def test_executor_normal_select_returns_cache_without_gate(monkeypatch):
    asyncio, executor, warehouse, records, adapter, cache, sql_hash = (
        _executor_for_cache_tests(monkeypatch)
    )
    orders_sql = "SELECT amount FROM sales.public.orders"
    cached = {
        "columns": ["amount"],
        "rows": [[42]],
        "rows_returned": 1,
    }
    asyncio.run(
        cache.set(
            sql_hash(orders_sql, max_rows=10000, catalog="sales", schema_name="public"),
            str(warehouse.id),
            cached,
        )
    )

    gate_calls: list[object] = []

    def fail_gate(**_kwargs):
        gate_calls.append(1)
        raise AssertionError("gate must not run on cache hit")

    monkeypatch.setattr("app.sql_warehouse.query.executor.gate_sql", fail_gate)

    result = asyncio.run(
        executor.run(
            warehouse=warehouse,
            sql=orders_sql,
            user_id="u1",
            workspace_id="ws",
            metric_views=_VIEWS,
            catalog="sales",
            schema_name="public",
        )
    )
    assert result["cache_hit"] is True
    assert result["rows"] == [[42]]
    assert gate_calls == []
    adapter.execute.assert_not_called()
    records.create.assert_called_once()