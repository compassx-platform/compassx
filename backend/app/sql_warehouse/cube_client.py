"""Call Cube Core SQL HTTP API."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import jwt

from app.catalog.metric_views.errors import ENGINE_MESSAGE
from app.sql_warehouse.query.metric_gate import MetricGateError

CUBE_TIMEOUT_SEC = 30.0


def cube_configured() -> bool:
    return bool((os.environ.get("CUBE_SERVICE_URL") or "").strip())


def _secret() -> str:
    return (os.environ.get("CUBEJS_API_SECRET") or "").strip()


def _token(security_context: dict[str, Any]) -> str:
    secret = _secret()
    if not secret:
        raise MetricGateError(ENGINE_MESSAGE)
    payload = {
        **security_context,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def execute_cube_sql(
    sql: str,
    *,
    workspace_id: str,
    user_id: str,
    owner_id: str,
    warehouse_id: str,
) -> dict[str, Any]:
    base = (os.environ.get("CUBE_SERVICE_URL") or "").strip().rstrip("/")
    if not base:
        raise MetricGateError(ENGINE_MESSAGE)
    token = _token({
        "workspace_id": workspace_id,
        "user_id": user_id,
        "owner_id": owner_id,
        "warehouse_id": warehouse_id,
    })
    try:
        response = httpx.post(
            f"{base}/cubejs-api/v1/cubesql",
            headers={"Authorization": token, "Content-Type": "application/json"},
            json={"query": sql},
            timeout=CUBE_TIMEOUT_SEC,
        )
    except httpx.HTTPError as exc:
        raise MetricGateError(ENGINE_MESSAGE) from exc
    if response.status_code != 200:
        raise MetricGateError(ENGINE_MESSAGE)
    return _normalize_cube_result(_parse_cubesql_body(response.text))


def _parse_cubesql_body(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        raise MetricGateError(ENGINE_MESSAGE)
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    schema = None
    rows: list[Any] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            chunk = json.loads(line)
        except json.JSONDecodeError as exc:
            raise MetricGateError(ENGINE_MESSAGE) from exc
        if not isinstance(chunk, dict):
            continue
        if chunk.get("error"):
            raise MetricGateError(ENGINE_MESSAGE)
        if chunk.get("schema") is not None:
            schema = chunk.get("schema")
        data = chunk.get("data")
        if isinstance(data, list):
            rows.extend(data)
    return {"schema": schema or [], "data": rows}


def _normalize_cube_result(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise MetricGateError(ENGINE_MESSAGE)
    if body.get("error"):
        raise MetricGateError(ENGINE_MESSAGE)
    data = body.get("data") or body.get("results") or []
    schema = body.get("schema") or []
    columns: list[str] = []
    rows: list[list[Any]] = []
    if isinstance(schema, list):
        for col in schema:
            if isinstance(col, dict):
                columns.append(str(col.get("name") or col.get("column") or ""))
            else:
                columns.append(str(col))
    if isinstance(data, list) and data and isinstance(data[0], dict):
        if not columns:
            columns = list(data[0].keys())
        rows = [[row.get(col) for col in columns] for row in data]
    elif isinstance(data, list):
        rows = [list(row) if isinstance(row, (list, tuple)) else [row] for row in data]
    return {
        "columns": columns,
        "rows": rows,
        "rows_returned": len(rows),
        "row_count": len(rows),
        "truncated": False,
        "bytes_scanned": 0,
        "duration_ms": 0,
        "execution_time_ms": 0,
        "query_analysis": None,
    }
