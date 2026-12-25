"""HTTP service for metric view SQL rewrite and refresh."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Generator
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlglot import exp, parse

from app.database import get_account_db
from app.metrics.rewrite import rewrite_metric_sql
from app.metrics.validate import MetricError
from app.ontology.context.metric_views import (
    WORKSPACE_VIEW_MESSAGE,
    refresh_sql,
    request_refresh,
)
from app.ontology.context.models import OntologyMetricView

logger = logging.getLogger(__name__)

INVALID_BODY_MESSAGE = "The request body is invalid."

app = FastAPI(title="Metric Service")


@app.exception_handler(RequestValidationError)
async def request_validation_error_handler(
    _request: object, _exc: RequestValidationError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": INVALID_BODY_MESSAGE})


def get_metric_db() -> Generator[Session, None, None]:
    yield from get_account_db()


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


def _identifier_value(node: exp.Expression | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Identifier):
        return node.name
    return str(node)


def _table_reference_from_sql(
    sql: str, *, default_catalog: str, default_schema: str
) -> tuple[str, str, str]:
    try:
        statements = parse(sql, read="duckdb")
    except Exception as exc:
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        ) from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    select = statements[0]
    from_ = select.args.get("from_") or select.args.get("from")
    if from_ is None:
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    table = from_.this
    if not isinstance(table, exp.Table):
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    catalog = _identifier_value(table.catalog) or default_catalog
    schema = _identifier_value(table.db) or default_schema
    name = _identifier_value(table.this) or ""
    if not name:
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    return catalog, schema, name


def _qualify_rewrite_sql(
    sql: str, *, default_catalog: str, default_schema: str
) -> str:
    try:
        statements = parse(sql, read="duckdb")
    except Exception as exc:
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        ) from exc
    if len(statements) != 1 or not isinstance(statements[0], exp.Select):
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    select = statements[0]
    from_ = select.args.get("from_") or select.args.get("from")
    if from_ is None:
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    table = from_.this
    if not isinstance(table, exp.Table):
        raise MetricError(
            "Filters and grouping on a metric view use its dimensions."
        )
    if _identifier_value(table.catalog):
        return sql
    if _identifier_value(table.db):
        table.set("catalog", exp.to_identifier(default_catalog))
        return select.sql(dialect="duckdb")
    table.set("catalog", exp.to_identifier(default_catalog))
    table.set("db", exp.to_identifier(default_schema))
    return select.sql(dialect="duckdb")


def _load_metric_view(
    db: Session,
    workspace_id: str,
    catalog: str,
    schema: str,
    name: str,
) -> OntologyMetricView | None:
    return db.execute(
        select(OntologyMetricView).where(
            OntologyMetricView.workspace_id == workspace_id,
            OntologyMetricView.catalog_name == catalog,
            OntologyMetricView.schema_name == schema,
            OntologyMetricView.name == name,
        )
    ).scalar_one_or_none()


class RewriteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    workspace_id: str
    sql: str
    catalog: str
    schema_name: str = Field(alias="schema")


class RefreshRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    workspace_id: str
    catalog: str
    schema_name: str = Field(alias="schema")
    name: str


@app.post("/v1/rewrite")
def rewrite_endpoint(
    body: RewriteRequest,
    db: Annotated[Session, Depends(get_metric_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    _require_bearer(authorization)
    try:
        catalog, schema, name = _table_reference_from_sql(
            body.sql,
            default_catalog=body.catalog,
            default_schema=body.schema_name,
        )
    except MetricError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    view = _load_metric_view(db, body.workspace_id, catalog, schema, name)
    if view is None:
        raise HTTPException(status_code=422, detail=WORKSPACE_VIEW_MESSAGE)

    try:
        qualified_sql = _qualify_rewrite_sql(
            body.sql,
            default_catalog=body.catalog,
            default_schema=body.schema_name,
        )
        result = rewrite_metric_sql(view, qualified_sql)
    except MetricError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        "sql": result.sql,
        "metric_view_id": view.id,
        "used_materialization": result.used_materialization,
        "reason": result.reason,
    }


@app.post("/v1/refresh")
def refresh_endpoint(
    body: RefreshRequest,
    db: Annotated[Session, Depends(get_metric_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    _require_bearer(authorization)
    view = _load_metric_view(
        db, body.workspace_id, body.catalog, body.schema_name, body.name
    )
    if view is None:
        raise HTTPException(status_code=422, detail=WORKSPACE_VIEW_MESSAGE)
    try:
        sql = refresh_sql(view)
    except MetricError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"sql": sql}


def due_views(db: Session, now: datetime) -> list[OntologyMetricView]:
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    rows = db.execute(select(OntologyMetricView)).scalars().all()
    due: list[OntologyMetricView] = []
    for view in rows:
        last = view.last_refreshed_at
        if last is None:
            due.append(view)
            continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        age = now - last
        interval = timedelta(minutes=view.refresh_interval_minutes)
        if age >= interval:
            due.append(view)
    return due


def run_due_refreshes(
    db: Session, now: datetime, post: Callable[[str], int]
) -> None:
    for view in due_views(db, now):
        status_holder: dict[str, int] = {}

        def capturing_post(sql: str, _post: Callable[[str], int] = post) -> int:
            code = _post(sql)
            status_holder["code"] = code
            return code

        request_refresh(view, capturing_post)
        db.commit()
        code = status_holder.get("code", 0)
        logger.info(
            "metric refresh metric_view_id=%s status=%s",
            view.id,
            code,
        )