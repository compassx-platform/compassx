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

_REDIRECT_CODES = {301, 302, 303}


class MetricGateError(Exception):
    def __init__(self, sentence: str) -> None:
        self.sentence = sentence
        super().__init__(sentence)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        del req, fp, code, msg, headers, newurl
        return None


def _urlopen_no_redirect(request: urllib.request.Request, *, timeout: float):
    opener = urllib.request.build_opener(_NoRedirect())
    return opener.open(request, timeout=timeout)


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


def _raise_for_nul_byte(sql: str) -> None:
    prefix = sql.split("\x00", 1)[0]
    try:
        statements = parse(prefix, read="duckdb")
    except Exception:
        statements = []
    for statement in statements:
        for table in statement.find_all(exp.Table):
            name = _identifier_value(table.this) or ""
            if name.endswith("__mat"):
                raise MetricGateError(MAT_TABLE_MESSAGE)
    raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE)


def _parse_statements_strict(sql: str) -> list[exp.Expression]:
    if "\x00" in sql:
        _raise_for_nul_byte(sql)
    try:
        return parse(sql, read="duckdb")
    except Exception as exc:
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from exc


def _safe_parse_statements(sql: str) -> list[exp.Expression] | None:
    if "\x00" in sql:
        return None
    try:
        return parse(sql, read="duckdb")
    except Exception:
        return None


def _references_materialization_in_statements(
    statements: Collection[exp.Expression],
) -> bool:
    for statement in statements:
        for table in statement.find_all(exp.Table):
            name = _identifier_value(table.this) or ""
            if name.endswith("__mat"):
                return True
    return False


def _mentions_metric_view_in_statements(
    statements: Collection[exp.Expression],
    *,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> bool:
    view_set = set(metric_views)
    for statement in statements:
        for node in statement.walk():
            if isinstance(node, (exp.Anonymous, exp.Func)):
                if (node.name or "").upper() == "MEASURE":
                    return True
        for table in statement.find_all(exp.Table):
            if _table_reference(table, catalog=catalog, schema=schema) in view_set:
                return True
    return False


def mentions_metric_view(
    sql: str,
    *,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> bool:
    statements = _safe_parse_statements(sql)
    if statements is None:
        return False
    return _mentions_metric_view_in_statements(
        statements, metric_views=metric_views, catalog=catalog, schema=schema
    )


def requires_metric_gate_before_cache(
    sql: str,
    *,
    metric_views: Collection[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> bool:
    if "\x00" in sql:
        return True
    statements = _safe_parse_statements(sql)
    if statements is None:
        return True
    if _references_materialization_in_statements(statements):
        return True
    return _mentions_metric_view_in_statements(
        statements, metric_views=metric_views, catalog=catalog, schema=schema
    )


def is_metric_refresh_sql(sql: str) -> bool:
    if not sql.lstrip().upper().startswith("CREATE OR REPLACE TABLE"):
        return False
    if "\x00" in sql:
        return False
    try:
        statements = parse(sql, read="duckdb")
    except Exception:
        return False
    if len(statements) != 1:
        return False
    statement = statements[0]
    if not isinstance(statement, exp.Create):
        return False
    target = statement.this
    if not isinstance(target, exp.Table):
        return False
    name = _identifier_value(target.this) or ""
    return name.endswith("__mat")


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
        with _urlopen_no_redirect(request, timeout=3) as response:
            status = int(response.status)
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in _REDIRECT_CODES:
            raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError):
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE) from None
    if status in _REDIRECT_CODES:
        raise MetricGateError(METRIC_REWRITE_FAIL_MESSAGE)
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
    statements = _parse_statements_strict(sql)
    if _references_materialization_in_statements(statements):
        raise MetricGateError(MAT_TABLE_MESSAGE)

    if not _mentions_metric_view_in_statements(
        statements, metric_views=metric_views, catalog=catalog, schema=schema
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