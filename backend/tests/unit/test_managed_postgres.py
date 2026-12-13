"""Managed Postgres catalogs: names, DDL, and catalog records."""

from types import SimpleNamespace

import pytest

from app.catalog.managed_postgres.names import normalize_name, uses_connected_postgres
from app.catalog.managed_postgres.records import create_managed_catalog, create_managed_table
from app.catalog.managed_postgres.sql import ColumnSpec, create_table_statements
from app.catalog.managed_postgres.store import ManagedPostgres, ensure_file_upload_allowed
from app.catalog.models import CatalogTableType


class FakeExecutor:
    def __init__(self, fail_on=None, exists=False):
        self.fail_on = fail_on
        self.exists = exists
        self.statements = []

    def scalar(self, database, sql, params=None):
        self.statements.append((database, sql, params))
        if "pg_database" in sql:
            return 1 if self.exists else None
        return None

    def execute(self, database, sql, params=None):
        self.statements.append((database, sql, params))
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError(self.fail_on)

    def query(self, database, sql, params=None):
        self.statements.append((database, sql, params))
        return []


class FakeDB:
    def __init__(self, fail_commit=False):
        self.fail_commit = fail_commit
        self.added = []

    def query(self, model):
        return self

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        if self.fail_commit:
            raise RuntimeError("flush failed")

    def commit(self):
        if self.fail_commit:
            raise RuntimeError("commit failed")

    def rollback(self):
        return None

    def refresh(self, obj):
        return None


def _store(executor):
    return ManagedPostgres(executor, account_db="compassx_account", system_db="compassx_system")


def _sql(executor):
    return [item[1] for item in executor.statements]


def test_bad_catalog_name_runs_no_statement():
    executor = FakeExecutor()
    with pytest.raises(ValueError):
        normalize_name("1sales")
    assert executor.statements == []


def test_protected_database_name_runs_no_create():
    executor = FakeExecutor()
    store = _store(executor)
    with pytest.raises(ValueError):
        store.create_database("compassx_account")
    with pytest.raises(ValueError):
        store.create_database("compassx_system")
    with pytest.raises(ValueError):
        store.create_database("postgres")
    assert not any(sql.startswith("CREATE DATABASE") for sql in _sql(executor))


def test_create_catalog_enables_vector_and_stores_managed_type():
    executor = FakeExecutor()
    db = FakeDB()
    body = SimpleNamespace(name="Sales", description="Orders")
    catalog = create_managed_catalog(db, body, {"email": "a@b.c"}, store=_store(executor))
    sql = _sql(executor)
    assert 'CREATE DATABASE "sales"' in sql
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert catalog.catalog_type == "managed_postgres"
    assert catalog.database_name == "sales"
    assert catalog.connection_id is None


def test_failed_extension_drops_database_and_saves_nothing():
    executor = FakeExecutor(fail_on="CREATE EXTENSION")
    db = FakeDB()
    body = SimpleNamespace(name="sales", description=None)
    with pytest.raises(ValueError):
        create_managed_catalog(db, body, {"email": "a@b.c"}, store=_store(executor))
    assert any(sql.startswith("DROP DATABASE") for sql in _sql(executor))
    assert db.added == []


def test_vector_sql_adds_cosine_index_only_when_requested():
    plain = create_table_statements(
        "analytics",
        "orders",
        [ColumnSpec("embedding", "vector", True, 1536, None)],
    )
    indexed = create_table_statements(
        "analytics",
        "orders",
        [ColumnSpec("embedding", "vector", True, 1536, "cosine")],
    )
    assert "vector(1536)" in plain[0]
    assert len(plain) == 1
    assert "vector(1536)" in indexed[0]
    assert 'USING hnsw ("embedding" vector_cosine_ops)' in indexed[1]


def test_failed_index_drops_table_and_stores_no_row():
    executor = FakeExecutor(fail_on="CREATE INDEX")
    db = FakeDB()
    catalog = SimpleNamespace(id="cat", name="sales", database_name="sales")
    schema = SimpleNamespace(id="sch", name="analytics")
    body = SimpleNamespace(
        name="orders",
        description=None,
        columns=[SimpleNamespace(name="embedding", data_type="vector", nullable=True, dimension=1536, similarity_index="cosine")],
    )
    with pytest.raises(ValueError):
        create_managed_table(db, catalog, schema, body, {"email": "a@b.c"}, store=_store(executor))
    assert any(sql.startswith("DROP TABLE") for sql in _sql(executor))
    assert db.added == []


def test_delete_catalog_refuses_protected_names():
    executor = FakeExecutor()
    store = _store(executor)
    for name in ("compassx_account", "compassx_system", "postgres"):
        with pytest.raises(ValueError):
            store.drop_database(name)
    assert executor.statements == []


def test_managed_catalog_is_not_browsed_as_connected_postgres():
    managed = SimpleNamespace(catalog_type="managed_postgres", connection_id=None, database_name="sales")
    connected = SimpleNamespace(catalog_type="postgres", connection_id="1", database_name="sales")
    assert uses_connected_postgres(managed) is False
    assert uses_connected_postgres(connected) is True


def test_file_upload_rejects_managed_catalog():
    with pytest.raises(ValueError, match="File upload"):
        ensure_file_upload_allowed("managed_postgres")
    ensure_file_upload_allowed("postgres")
    ensure_file_upload_allowed("iceberg")


def test_saved_table_uses_managed_postgres_type():
    executor = FakeExecutor()
    db = FakeDB()
    catalog = SimpleNamespace(id="cat", name="sales", database_name="sales")
    schema = SimpleNamespace(id="sch", name="analytics")
    body = SimpleNamespace(
        name="orders",
        description="daily",
        columns=[SimpleNamespace(name="order_id", data_type="int64", nullable=False, dimension=None, similarity_index=None)],
    )
    table = create_managed_table(db, catalog, schema, body, {"email": "a@b.c"}, store=_store(executor))
    assert table.table_type == CatalogTableType.MANAGED_POSTGRES
    assert table.pg_schema == "analytics"
    assert table.pg_table == "orders"
    assert table.connection_id is None


def test_warehouse_attaches_managed_catalog_as_postgres(db_session, monkeypatch):
    from app.catalog.models import UnifiedCatalog
    from app.sql_warehouse.catalog.duckdb_resolver import build_duckdb_catalog_plan

    db_session.add(UnifiedCatalog(
        name="e2e_sales",
        catalog_type="managed_postgres",
        database_name="e2e_sales",
        created_by="test",
    ))
    db_session.commit()
    monkeypatch.setattr("app.sql_warehouse.catalog.duckdb_resolver.AccountSessionLocal", lambda: db_session)
    plan = build_duckdb_catalog_plan(db_session)
    attach = [sql for sql in plan.setup_sql if "ATTACH" in sql and "e2e_sales" in sql]
    assert len(attach) == 1
    assert "TYPE postgres" in attach[0]
    assert "dbname=e2e_sales" in attach[0]
    assert not any(":memory:" in sql and "e2e_sales" in sql for sql in plan.setup_sql)
