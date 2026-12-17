"""Rewrite metric-view SQL before warehouse execution."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Collection, Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlglot import exp, parse

from app.ontology.context.models import OntologyMetricView

MAT_TABLE_MESSAGE = "That table is a metric materialization."
DUCKDB_WAREHOUSE_MESSAGE = "Metric views run on the DuckDB warehouse."
METRIC_REWRITE_FAIL_MESSAGE = "The metric service could not rewrite this query."
METRIC_REFRESH_REJECT_MESSAGE = "That statement is not a metric refresh."

RewriteClient = Callable[..., Mapping[str, Any]]


class MetricGateError(Exception):
    def __init__(self, sentence: str) -> None:
        self.sentence = sentence
        super().__init__(sentence)


def visible_table_name(name: str) -> bool:
    return not name.endswith("__mat")


def workspace_metric_view_refs(
    account_db: Session, workspace_id: str
) -> set[tuple[str, str, str]]:
    rows = account_db.execute(
        select(
            OntologyMetricView.catalog_name,
            OntologyMetricView.schema_name,
            OntologyMetricView.name,
        ).where(OntologyMetricView.workspace_id == workspace_id)
    ).all()
    return {(catalog, schema, name) for catalog, schema, name in rows}


def _identifier_value(node: exp.Expression | None) -> str | None:
    if node is None:
        return None
    if isinstance(node, exp.Identifier):
        return node.name
    return str(node)


def _table_reference(
    table: exp.Table, *, catalog: str, schema: str
) -> tuple[str, str, str]:
    table_catalog = _identifier_value(table.catalog)
    table_schema = _identifier_value(table.db)
    name = _identifier_value(table.this) or ""
    if table_catalog:
        return table_catalog, table_schema or "", name
    if table_schema:
        return catalog, table_schema, name
    return catalog, schema, name


def _parsed_statements(sql: str) -> list[exp.Expression]:
    try:
        return parse(sql, read="duckdb")
    except Exception:
        return []


def _references_materialization_table(sql: str) -> bool:
    for statement in _parsed_statements(sql):
        for table in statement.find_all(exp.Table):
            name = _identifier_value(table.this) or ""
            if name.endswith("__mat"):
                return True
    return False


def mentions_metric_view(
    sql: str,
    *,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> bool:
    view_set = set(metric_views)
    for statement in _parsed_statements(sql):
        for node in statement.walk():
            if isinstance(node, (exp.Anonymous, exp.Func)):
                if (node.name or "").upper() == "MEASURE":
                    return True
        for table in statement.find_all(exp.Table):
            if _table_reference(table, catalog=catalog, schema=schema) in view_set:
                return True
    return False


def requires_metric_gate_before_cache(
    sql: str,
    *,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> bool:
    if _references_materialization_table(sql):
        return True
    return mentions_metric_view(
        sql, metric_views=metric_views, catalog=catalog, schema=schema
    )


def is_metric_refresh_sql(sql: str) -> bool:
    if not sql.lstrip().upper().startswith("CREATE OR REPLACE TABLE"):
        return False
    for statement in _parsed_statements(sql):
        if not isinstance(statement, exp.Create):
            continue
        target = statement.this
        if not isinstance(target, exp.Table):
            continue
        name = _identifier_value(target.this) or ""
        return name.endswith("__mat")
    return False


def _default_rewrite_client(
    *,
    workspace_id: str,
    sql: str,
    catalog: str,
    schema: str,
) -> Mapping[str, Any]:
    base = (os.environ.get("METRIC_SERVICE_URL") or "").strip().rstrip("/")
    if not base:
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE)
    token = (os.environ.get("METRIC_SERVICE_TOKEN") or "").strip()
    url = f"{base}/v1/rewrite"
    payload = {
        "workspace_id": workspace_id,
        "sql": sql,
        "catalog": catalog,
        "schema": schema,
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            status = int(response.status)
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError:
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None
    if status != 200 or not isinstance(body, dict) or not body.get("sql"):
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE)
    return body


def gate_sql(
    *,
    engine: str,
    sql: str,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
    workspace_id: str,
    rewrite_client: RewriteClient | None = None,
) -> str:
    if _references_materialization_table(sql):
        raise MetricGateError(MAT_TABLE_MESSAGE)

    if not mentions_metric_view(
        sql, metric_views=metric_views, catalog=catalog, schema=schema
    ):
        return sql

    if engine != "duckdb":
        raise MetricGateError(DUCKDB_WAREHOUSE_MESSAGE)

    client = rewrite_client or _default_rewrite_client
    try:
        response = client(
            workspace_id=workspace_id,
            sql=sql,
            catalog=catalog,
            schema=schema,
        )
    except MetricGateError:
        raise
    except Exception:
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None

    if not isinstance(response, Mapping) or not response.get("sql"):
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE)
    return str(response["sql"])