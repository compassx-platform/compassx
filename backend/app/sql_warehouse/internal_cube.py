"""Owner-run source SQL for the Cube driver."""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlglot import exp, parse

from app.catalog.metric_views.service import workspace_metric_views
from app.catalog.metric_views.errors import (
    DUCKDB_SOURCE_MESSAGE,
    INNER_SQL_MESSAGE,
    OWNER_SOURCE_MESSAGE,
)
from app.database import get_account_db, get_system_db
from app.governance.privileges import Privilege
from app.governance.resolver import load_permission_set, Principal
from app.governance.securable import Securable
from app.sql_warehouse.catalog.duckdb_resolver import build_duckdb_catalog_plan
from app.sql_warehouse.engine.router import get_adapter
from app.sql_warehouse.models import SqlWarehouse
from app.sql_warehouse.query.metric_gate import MetricGateError

router = APIRouter(tags=["internal-cube-source"])


class SourceQueryBody(BaseModel):
    sql: str
    owner_id: str
    workspace_id: str
    warehouse_id: str | None = None


def _token() -> str:
    return (os.environ.get("CUBE_SERVICE_TOKEN") or os.environ.get("COMPASSX_CUBE_TOKEN") or "").strip()


def _require_bearer(authorization: str | None) -> None:
    token = _token()
    if not token or not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if authorization[len("Bearer ") :] != token:
        raise HTTPException(status_code=401, detail="Unauthorized")


def reject_metric_source_sql(sql: str, metric_views: set[tuple[str, str, str]] | None = None) -> None:
    if "measure(" in sql.lower():
        raise MetricGateError(INNER_SQL_MESSAGE)
    try:
        statements = parse(sql, read="duckdb")
    except Exception as exc:
        raise MetricGateError(INNER_SQL_MESSAGE) from exc
    views = metric_views or set()
    view_names = {name for _, _, name in views}
    for statement in statements:
        if not isinstance(statement, exp.Select):
            raise MetricGateError(INNER_SQL_MESSAGE)
        for table in statement.find_all(exp.Table):
            name = table.name
            catalog = table.catalog
            schema = table.db
            if name and name.endswith("__mat"):
                raise MetricGateError(INNER_SQL_MESSAGE)
            if catalog and schema and (catalog, schema, name) in views:
                raise MetricGateError(INNER_SQL_MESSAGE)
            if name in view_names:
                raise MetricGateError(INNER_SQL_MESSAGE)


def _duckdb_warehouse(
    db: Session, warehouse_id: str | None, workspace_id: str | None = None
) -> SqlWarehouse | None:
    if warehouse_id:
        warehouse = db.get(SqlWarehouse, warehouse_id)
        if warehouse is not None and warehouse.engine == "duckdb":
            if workspace_id and getattr(warehouse, "workspace_id", None) not in (None, workspace_id):
                warehouse = None
            else:
                return warehouse
    stmt = select(SqlWarehouse).where(SqlWarehouse.engine == "duckdb")
    if workspace_id:
        stmt = stmt.where(SqlWarehouse.workspace_id == workspace_id)
    warehouse = db.scalars(stmt.filter(SqlWarehouse.is_default.is_(True))).first()
    if warehouse:
        return warehouse
    return db.scalars(stmt.order_by(SqlWarehouse.created_at.asc())).first()


@router.post("/internal/cube/source-query")
async def source_query(
    body: SourceQueryBody,
    authorization: str | None = Header(default=None),
    system_db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    _require_bearer(authorization)
    views = {
        (v.catalog_name, v.schema_name, v.name)
        for v in workspace_metric_views(account_db, body.workspace_id)
    }
    try:
        reject_metric_source_sql(body.sql, views)
    except MetricGateError as exc:
        raise HTTPException(status_code=400, detail=exc.sentence) from exc

    warehouse = _duckdb_warehouse(system_db, body.warehouse_id, body.workspace_id)
    if warehouse is None:
        raise HTTPException(status_code=400, detail=DUCKDB_SOURCE_MESSAGE)

    from app.database import AccountSessionLocal
    from app.sql_warehouse.metric_auth import principal_for_user

    account_db_for_principal = AccountSessionLocal()
    try:
        principal = principal_for_user(
            account_db_for_principal, system_db, body.owner_id, body.workspace_id
        )
    finally:
        account_db_for_principal.close()
    permissions = load_permission_set(system_db, principal, body.workspace_id)
    try:
        statements = parse(body.sql, read="duckdb")
    except Exception:
        statements = []
    for statement in statements:
        for table in statement.find_all(exp.Table):
            catalog = table.catalog
            schema = table.db
            name = table.name
            if not name:
                continue
            if not catalog or not schema:
                raise HTTPException(status_code=400, detail=OWNER_SOURCE_MESSAGE)
            securable = Securable.table(catalog, schema, name)
            if not permissions.can(Privilege.SELECT, securable):
                raise HTTPException(status_code=400, detail=OWNER_SOURCE_MESSAGE)

    adapter = get_adapter(warehouse)
    setup_sql = build_duckdb_catalog_plan(system_db, sql=body.sql).setup_sql
    result = await adapter.execute(
        sql=body.sql,
        query_id=f"cube-source-{body.workspace_id}",
        timeout_sec=60,
        max_threads=None,
        max_memory_mb=None,
        setup_sql=setup_sql,
    )
    return {"columns": result.columns, "rows": result.rows}
