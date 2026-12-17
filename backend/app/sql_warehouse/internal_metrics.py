"""Internal HTTP endpoints for the metric scheduler."""

from __future__ import annotations

import os
import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_system_db
from app.sql_warehouse.engine.router import get_adapter
from app.sql_warehouse.models import SqlWarehouse
from app.sql_warehouse.query.metric_gate import (
    DUCKDB_WAREHOUSE_MESSAGE,
    METRIC_REFRESH_REJECT_MESSAGE,
    is_metric_refresh_sql,
)

router = APIRouter(tags=["internal-metrics"])


class RefreshBody(BaseModel):
    sql: str


def _server_token() -> str:
    return (os.environ.get("METRIC_SERVICE_TOKEN") or "").strip()


def _require_bearer(authorization: str | None) -> None:
    token = _server_token()
    if not token:
        raise HTTPException(status_code=401, detail="Unauthorized")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if authorization[len("Bearer ") :] != token:
        raise HTTPException(status_code=401, detail="Unauthorized")


def _default_duckdb_warehouse(db: Session) -> SqlWarehouse | None:
    stmt = select(SqlWarehouse).where(SqlWarehouse.engine == "duckdb")

    wh = db.scalars(stmt.filter(SqlWarehouse.is_default.is_(True))).first()
    if wh:
        return wh

    wh = db.scalars(stmt.filter(SqlWarehouse.name == "default")).first()
    if wh:
        return wh

    return db.scalars(stmt.order_by(SqlWarehouse.created_at.asc())).first()


async def _production_refresh_execute(
    sql: str, *, db: Session, data_db: Session
) -> None:
    del data_db
    warehouse = _default_duckdb_warehouse(db)
    if warehouse is None:
        raise HTTPException(status_code=502, detail=DUCKDB_WAREHOUSE_MESSAGE)
    adapter = get_adapter(warehouse)
    policy = warehouse.resource_policy or {}
    await adapter.execute(
        sql=sql,
        query_id=str(uuid.uuid4()),
        timeout_sec=int(policy.get("query_timeout_sec", 300)),
        max_threads=policy.get("max_threads"),
        max_memory_mb=policy.get("max_memory_mb"),
        setup_sql=None,
    )


def get_refresh_execute(
    db: Session = Depends(get_system_db),
    data_db: Session = Depends(get_system_db),
) -> Callable[[str], Awaitable[None]]:
    async def run(sql: str) -> None:
        await _production_refresh_execute(sql, db=db, data_db=data_db)

    return run


@router.post("/internal/metrics/refresh", status_code=200)
async def metrics_refresh(
    body: RefreshBody,
    authorization: Annotated[str | None, Header()] = None,
    execute: Callable[[str], Awaitable[None]] = Depends(get_refresh_execute),
) -> dict[str, str]:
    _require_bearer(authorization)
    if not is_metric_refresh_sql(body.sql):
        raise HTTPException(status_code=400, detail=METRIC_REFRESH_REJECT_MESSAGE)
    await execute(body.sql)
    return {}