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

from app.catalog.metric_views.service import workspace_metric_views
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
    refs = {
        (view.catalog_name, view.schema_name, view.name)
        for view in workspace_metric_views(account_db, workspace_id)
    }
    rows = account_db.execute(
        select(
            OntologyMetricView.catalog_name,
            OntologyMetricView.schema_name,
            OntologyMetricView.name,
        ).where(OntologyMetricView.workspace_id == workspace_id)
    ).all()
    refs.update((catalog, schema, name) for catalog, schema, name in rows)
    return refs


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


STAR_MESSAGE = "Metric view queries cannot use SELECT *."
SELECT_VIEW_MESSAGE = "You need SELECT on this metric view."
UNKNOWN_VIEW_MESSAGE = "That metric view is not in this workspace."
MEASURE_REQUIRES_VIEW = "MEASURE() requires a metric view."
JOIN_MESSAGE = "This query uses more than one metric view or a join."
ENGINE_MESSAGE = "The metric engine could not run this query."


def catalog_views_in_sql(
    sql: str,
    *,
    catalog_views: set[tuple[str, str, str]],
    catalog: str,
    schema: str,
) -> list[tuple[str, str, str]]:
    statements = _parse_statements_strict(sql)
    found: list[tuple[str, str, str]] = []
    for statement in statements:
        for table in statement.find_all(exp.Table):
            ref = _table_reference(table, catalog=catalog, schema=schema)
            if ref in catalog_views and ref not in found:
                found.append(ref)
    return found


def prepare_cube_sql(
    sql: str,
    *,
    catalog: str,
    schema: str,
    view_ref: tuple[str, str, str],
    yaml_definition: str,
) -> str:
    from app.catalog.metric_views.compile import cube_name, rewrite_sql_members
    from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml

    statements = _parse_statements_strict(sql)
    if len(statements) != 1:
        raise MetricGateError(JOIN_MESSAGE)
    statement = statements[0]
    if not isinstance(statement, exp.Select):
        # allow WITH whose body is a select of the metric view
        select = statement.find(exp.Select)
        if select is None:
            raise MetricGateError(JOIN_MESSAGE)
    else:
        select = statement

    if any(isinstance(expr, exp.Star) for expr in select.expressions):
        raise MetricGateError(STAR_MESSAGE)

    joins = list(select.args.get("joins") or [])
    tables = list(statement.find_all(exp.Table))
    metric_tables = [
        t for t in tables
        if _table_reference(t, catalog=catalog, schema=schema) == view_ref
    ]
    other_tables = [
        t for t in tables
        if _table_reference(t, catalog=catalog, schema=schema) != view_ref
        and not (_identifier_value(t.this) or "").endswith("__mat")
    ]
    # CTE outer queries may mention other tables after the metric view is aggregated.
    has_cte = statement.find(exp.With) is not None
    if (joins or other_tables) and not has_cte:
        raise MetricGateError(JOIN_MESSAGE)
    if len(metric_tables) != 1 and not has_cte:
        raise MetricGateError(JOIN_MESSAGE)

    doc = parse_metric_view_yaml(yaml_definition)
    rewritten = rewrite_sql_members(sql, doc)
    cube = cube_name(*view_ref)
    catalog_name, schema_name, name = view_ref
    for pattern in (
        f"{catalog_name}.{schema_name}.{name}",
        f'"{catalog_name}"."{schema_name}"."{name}"',
        f"{schema_name}.{name}",
        name,
    ):
        rewritten = rewritten.replace(pattern, cube)

    if "GROUP BY ALL" in rewritten.upper():
        fields = []
        for expr in select.expressions:
            if isinstance(expr, exp.Alias):
                expr = expr.this
            if isinstance(expr, (exp.Anonymous, exp.Func)) and (expr.name or "").upper() == "MEASURE":
                continue
            fields.append(expr.sql(dialect="duckdb"))
        if fields:
            rewritten = rewritten.replace("GROUP BY ALL", "GROUP BY " + ", ".join(fields))
            rewritten = rewritten.replace("group by all", "GROUP BY " + ", ".join(fields))
    return rewritten