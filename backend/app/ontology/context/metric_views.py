"""Metric view persistence and refresh for workspace ontology context."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sqlglot import exp, parse_one

from app.metrics.validate import (
    MEASURE_MESSAGE,
    EXPRESSION_MESSAGE,
    SCALAR_MESSAGE,
    MetricError,
    validate_dimension,
    validate_expression,
    validate_measure,
)
from app.ontology.context.domains import WORKSPACE_MESSAGE, DomainError
from app.ontology.context.grants import GrantError, has_grant
from app.ontology.context.models import (
    OntologyDomain,
    OntologyDomainAsset,
    OntologyMetricView,
)

REFRESH_INTERVAL_MESSAGE = "Refresh interval is at least 5 minutes."
SELECT_MESSAGE = "You need SELECT on every source table."
DIMENSION_GRAIN_MESSAGE = (
    "Filters and grouping on a metric view use its dimensions."
)
WORKSPACE_VIEW_MESSAGE = "That metric view is not in this workspace."
IDENT_NAME_MESSAGE = "Choose a metric view name that starts with a letter."

_IDENT_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")

CanSelect = Callable[[str, str, str], bool]


def _validate_ident_name(value: object) -> str:
    if not isinstance(value, str):
        raise MetricError(IDENT_NAME_MESSAGE)
    stripped = value.strip()
    if not stripped or not _IDENT_NAME.match(stripped):
        raise MetricError(IDENT_NAME_MESSAGE)
    return stripped


def _materialization_name(catalog_name: str, schema_name: str, name: str) -> str:
    return f"{catalog_name}.{schema_name}.{name}__mat"


def _require_save_grant(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    domain_id: str | None,
) -> OntologyDomain | None:
    if domain_id is None:
        if not has_grant(
            db, workspace_id, user_id, role, "manage_domain", None
        ):
            raise GrantError("You cannot change this domain.")
        return None
    domain = db.get(OntologyDomain, domain_id)
    if domain is None or domain.workspace_id != workspace_id:
        raise DomainError(WORKSPACE_MESSAGE)
    if not has_grant(
        db, workspace_id, user_id, role, "manage_domain", domain_id
    ):
        raise GrantError("You cannot change this domain.")
    return domain


def _linked_domain_id(db: Session, workspace_id: str, view_id: str) -> str | None:
    domain_id = db.execute(
        select(OntologyDomainAsset.domain_id).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.asset_kind == "metric_view",
            OntologyDomainAsset.asset_id == view_id,
        )
    ).scalar_one_or_none()
    if domain_id is None:
        return None
    return str(domain_id)


def require_refresh_grant(
    db: Session, view: OntologyMetricView, user_id: str, role: str
) -> None:
    domain_id = _linked_domain_id(db, view.workspace_id, view.id)
    if domain_id is None:
        if not has_grant(
            db, view.workspace_id, user_id, role, "manage_domain", None
        ):
            raise GrantError("You cannot change this domain.")
        return
    if not has_grant(
        db, view.workspace_id, user_id, role, "manage_domain", domain_id
    ):
        raise GrantError("You cannot change this domain.")


def _validate_payload(
    payload: dict[str, Any], *, can_select: CanSelect
) -> tuple[int, list[dict[str, Any]], list[dict[str, Any]]]:
    refresh_interval = payload.get("refresh_interval_minutes", 60)
    if refresh_interval < 5:
        raise MetricError(REFRESH_INTERVAL_MESSAGE)

    dimensions = payload.get("dimensions") or []
    measures = payload.get("measures") or []
    dimension_names = set()
    for item in dimensions:
        if not isinstance(item, dict):
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        name = item.get("name")
        expr = item.get("expr")
        if not name or not expr:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        validate_dimension(str(expr))
        dimension_names.add(name)

    validated_measures: list[dict[str, Any]] = []
    for item in measures:
        if not isinstance(item, dict):
            raise MetricError(MEASURE_MESSAGE)
        name = item.get("name")
        expr = item.get("expr")
        if not name or not expr:
            raise MetricError(MEASURE_MESSAGE)
        meta = validate_measure(str(expr))
        validated_measures.append({**item, **meta})

    validate_expression(str(payload.get("filters") or ""))
    joins = payload.get("joins") or []
    for join in joins:
        if not isinstance(join, dict):
            raise MetricError(EXPRESSION_MESSAGE)
        on_sql = join.get("on_sql")
        if on_sql:
            validate_expression(str(on_sql))

    source_catalog = str(payload["source_catalog"])
    source_schema = str(payload["source_schema"])
    source_table = str(payload["source_table"])
    if not can_select(source_catalog, source_schema, source_table):
        raise MetricError(SELECT_MESSAGE)
    for join in joins:
        catalog = str(join.get("catalog", ""))
        schema = str(join.get("schema", ""))
        table = str(join.get("table", ""))
        if not can_select(catalog, schema, table):
            raise MetricError(SELECT_MESSAGE)

    mat_dims = payload.get("materialization_dimensions") or []
    for dim_name in mat_dims:
        if dim_name not in dimension_names:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)

    return refresh_interval, dimensions, validated_measures


def save_metric_view(
    db: Session,
    workspace_id: str,
    user_id: str,
    role: str,
    payload: dict[str, Any],
    *,
    can_select: CanSelect,
) -> OntologyMetricView:
    domain_id = payload.get("domain_id")
    _require_save_grant(db, workspace_id, user_id, role, domain_id)

    catalog_name = _validate_ident_name(payload.get("catalog_name"))
    schema_name = _validate_ident_name(payload.get("schema_name"))
    name = _validate_ident_name(payload.get("name"))

    refresh_interval, dimensions, validated_measures = _validate_payload(
        payload, can_select=can_select
    )
    mat_name = _materialization_name(catalog_name, schema_name, name)

    existing = db.execute(
        select(OntologyMetricView).where(
            OntologyMetricView.workspace_id == workspace_id,
            OntologyMetricView.catalog_name == catalog_name,
            OntologyMetricView.schema_name == schema_name,
            OntologyMetricView.name == name,
        )
    ).scalar_one_or_none()

    if existing is not None:
        _apply_fields(
            existing,
            payload,
            refresh_interval=refresh_interval,
            dimensions=dimensions,
            measures=validated_measures,
            materialization_name=mat_name,
        )
        view = existing
    else:
        view = OntologyMetricView(
            workspace_id=workspace_id,
            catalog_name=catalog_name,
            schema_name=schema_name,
            name=name,
            owner=user_id,
            created_by=user_id,
        )
        _apply_fields(
            view,
            payload,
            refresh_interval=refresh_interval,
            dimensions=dimensions,
            measures=validated_measures,
            materialization_name=mat_name,
        )
        try:
            with db.begin_nested():
                db.add(view)
                db.flush()
        except IntegrityError:
            if view in db:
                db.expunge(view)
            raced = db.execute(
                select(OntologyMetricView).where(
                    OntologyMetricView.workspace_id == workspace_id,
                    OntologyMetricView.catalog_name == catalog_name,
                    OntologyMetricView.schema_name == schema_name,
                    OntologyMetricView.name == name,
                )
            ).scalar_one()
            _apply_fields(
                raced,
                payload,
                refresh_interval=refresh_interval,
                dimensions=dimensions,
                measures=validated_measures,
                materialization_name=mat_name,
            )
            view = raced

    _sync_metric_view_domain_link(
        db, workspace_id, view.id, str(domain_id) if domain_id is not None else None
    )

    return view


def _apply_fields(
    view: OntologyMetricView,
    payload: dict[str, Any],
    *,
    refresh_interval: int,
    dimensions: list,
    measures: list,
    materialization_name: str,
) -> None:
    view.description = payload.get("description")
    view.source_catalog = str(payload["source_catalog"])
    view.source_schema = str(payload["source_schema"])
    view.source_table = str(payload["source_table"])
    view.joins = payload.get("joins") or []
    view.filters = payload.get("filters") or None
    if view.filters == "":
        view.filters = None
    view.dimensions = dimensions
    view.measures = measures
    view.materialization_dimensions = payload.get("materialization_dimensions") or []
    view.refresh_interval_minutes = refresh_interval
    view.materialization_name = materialization_name


def _metric_view_asset_filter(workspace_id: str, view_id: str):
    return (
        OntologyDomainAsset.workspace_id == workspace_id,
        OntologyDomainAsset.asset_kind == "metric_view",
        OntologyDomainAsset.asset_id == view_id,
    )


def _delete_other_metric_view_links(
    db: Session, workspace_id: str, view_id: str, target_domain_id: str
) -> None:
    asset_filter = _metric_view_asset_filter(workspace_id, view_id)
    with db.begin_nested():
        db.execute(
            delete(OntologyDomainAsset).where(
                *asset_filter,
                OntologyDomainAsset.domain_id != target_domain_id,
            )
        )
        db.flush()


def _sync_metric_view_domain_link(
    db: Session, workspace_id: str, view_id: str, domain_id: str | None
) -> None:
    asset_filter = _metric_view_asset_filter(workspace_id, view_id)
    if domain_id is None:
        with db.begin_nested():
            db.execute(delete(OntologyDomainAsset).where(*asset_filter))
            db.flush()
        return

    target_domain_id = str(domain_id)
    with db.begin_nested():
        db.execute(
            delete(OntologyDomainAsset).where(
                *asset_filter,
                OntologyDomainAsset.domain_id != target_domain_id,
            )
        )
        db.flush()

    existing = db.execute(
        select(OntologyDomainAsset).where(
            *asset_filter,
            OntologyDomainAsset.domain_id == target_domain_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return

    row = OntologyDomainAsset(
        workspace_id=workspace_id,
        domain_id=target_domain_id,
        asset_kind="metric_view",
        asset_id=view_id,
    )
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        if row in db:
            db.expunge(row)
        raced = db.execute(
            select(OntologyDomainAsset).where(
                *asset_filter,
                OntologyDomainAsset.domain_id == target_domain_id,
            )
        ).scalar_one_or_none()
        if raced is None:
            raise
        _delete_other_metric_view_links(
            db, workspace_id, view_id, target_domain_id
        )


def _quoted_table_node(catalog: str, schema: str, table: str) -> exp.Table:
    return exp.Table(
        this=exp.to_identifier(table),
        db=exp.to_identifier(schema),
        catalog=exp.to_identifier(catalog),
    )


def _quoted_table(catalog: str, schema: str, table: str) -> str:
    return _quoted_table_node(catalog, schema, table).sql(dialect="duckdb")


_FORBIDDEN_EMBED_ROOTS: tuple[type, ...] = (
    exp.Select,
    exp.Union,
    exp.With,
    exp.Copy,
    exp.Subquery,
)
if hasattr(exp, "Pragma"):
    _FORBIDDEN_EMBED_ROOTS = _FORBIDDEN_EMBED_ROOTS + (getattr(exp, "Pragma"),)


def _embed_expression(expr: str, *, message: str) -> exp.Expression:
    try:
        root = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricError(message) from exc
    if isinstance(root, _FORBIDDEN_EMBED_ROOTS):
        raise MetricError(message)
    for node in root.walk():
        if isinstance(node, exp.Subquery):
            raise MetricError(message)
    return root


def _embed_dimension(expr: str) -> exp.Expression:
    return _embed_expression(expr, message=SCALAR_MESSAGE)


def _embed_filter_or_join(expr: str) -> exp.Expression:
    return _embed_expression(expr, message=EXPRESSION_MESSAGE)


def _measure_inner_argument(measure_expr: str) -> exp.Expression:
    try:
        root = parse_one(measure_expr, read="duckdb")
    except Exception as exc:
        raise MetricError(MEASURE_MESSAGE) from exc
    if isinstance(root, exp.Alias):
        root = root.this
    if isinstance(root, exp.Distinct):
        root = root.parent
    if isinstance(root, exp.AggFunc):
        inner = root.args.get("this")
        if inner is not None:
            return inner.copy()
    if isinstance(root, exp.Anonymous):
        expressions = root.expressions or []
        if len(expressions) == 1:
            return expressions[0].copy()
    raise MetricError(MEASURE_MESSAGE)


def _safe_alias(name: str) -> exp.Identifier:
    return exp.to_identifier(name, quoted=not bool(_IDENT_NAME.match(name)))


def _refresh_select_expressions(view: OntologyMetricView) -> list[exp.Expression]:
    dim_by_name = {d["name"]: d for d in view.dimensions or []}
    grain = view.materialization_dimensions or []
    select_exprs: list[exp.Expression] = []
    for dim_name in grain:
        dim_meta = dim_by_name.get(dim_name)
        if dim_meta is None:
            raise MetricError(DIMENSION_GRAIN_MESSAGE)
        dim_expr = _embed_dimension(str(dim_meta["expr"]))
        select_exprs.append(exp.alias_(dim_expr, _safe_alias(dim_name), copy=False))

    for measure in view.measures or []:
        if not isinstance(measure, dict):
            continue
        kind = str(measure.get("kind") or "")
        name = str(measure.get("name") or "")
        expr = str(measure.get("expr") or "")
        if not name or not expr:
            continue
        if kind == "count_distinct":
            continue
        arg = _measure_inner_argument(expr)
        if kind == "sum":
            select_exprs.append(
                exp.alias_(exp.Sum(this=arg.copy()), _safe_alias(name), copy=False)
            )
        elif kind == "count":
            select_exprs.append(
                exp.alias_(exp.Count(this=arg.copy()), _safe_alias(name), copy=False)
            )
        elif kind == "min":
            select_exprs.append(
                exp.alias_(exp.Min(this=arg.copy()), _safe_alias(name), copy=False)
            )
        elif kind == "max":
            select_exprs.append(
                exp.alias_(exp.Max(this=arg.copy()), _safe_alias(name), copy=False)
            )
        elif kind == "avg":
            select_exprs.append(
                exp.alias_(
                    exp.Sum(this=arg.copy()),
                    _safe_alias(f"{name}_sum"),
                    copy=False,
                )
            )
            select_exprs.append(
                exp.alias_(
                    exp.Count(this=arg.copy()),
                    _safe_alias(f"{name}_count"),
                    copy=False,
                )
            )
    return select_exprs


def refresh_sql(view: OntologyMetricView) -> str:
    qualified = _quoted_table(
        view.catalog_name,
        view.schema_name,
        f"{view.name}__mat",
    )
    select_exprs = _refresh_select_expressions(view)
    query = exp.Select(expressions=select_exprs)
    query.set(
        "from_",
        exp.From(
            this=_quoted_table_node(
                view.source_catalog,
                view.source_schema,
                view.source_table,
            )
        ),
    )

    view_joins: list[exp.Join] = []
    for join in view.joins or []:
        if not isinstance(join, dict):
            continue
        join_table = _quoted_table_node(
            str(join["catalog"]),
            str(join["schema"]),
            str(join["table"]),
        )
        alias = join.get("alias")
        if alias:
            join_table.set(
                "alias",
                exp.TableAlias(this=exp.to_identifier(str(alias), quoted=True)),
            )
        on_sql = join.get("on_sql")
        view_joins.append(
            exp.Join(
                this=join_table,
                on=_embed_filter_or_join(str(on_sql)) if on_sql else None,
            )
        )
    if view_joins:
        query.set("joins", view_joins)

    if view.filters:
        query.set("where", exp.Where(this=_embed_filter_or_join(str(view.filters))))

    grain = view.materialization_dimensions or []
    dim_by_name = {d["name"]: d for d in view.dimensions or []}
    if grain:
        query.set(
            "group",
            exp.Group(
                expressions=[
                    _embed_dimension(str(dim_by_name[dim_name]["expr"]))
                    for dim_name in grain
                ]
            ),
        )

    return f"CREATE OR REPLACE TABLE {qualified} AS {query.sql(dialect='duckdb')}"


def request_refresh(view: OntologyMetricView, post: Callable[[str], int]) -> bool:
    sql = refresh_sql(view)
    status = post(sql)
    if status == 200:
        view.last_refreshed_at = datetime.now(timezone.utc)
        view.last_error = None
        return True
    view.last_error = f"refresh status {status}"
    return False


def default_refresh_post(sql: str) -> int:
    base = (os.environ.get("WAREHOUSE_INTERNAL_URL") or "").strip().rstrip("/")
    if not base:
        return 0
    token = os.environ.get("METRIC_SERVICE_TOKEN") or ""
    url = f"{base}/internal/metrics/refresh"
    data = json.dumps({"sql": sql}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return int(resp.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except urllib.error.URLError:
        return 0


def metric_view_payload(view: OntologyMetricView) -> dict[str, Any]:
    return {
        "id": view.id,
        "workspace_id": view.workspace_id,
        "catalog_name": view.catalog_name,
        "schema_name": view.schema_name,
        "name": view.name,
        "description": view.description,
        "source_catalog": view.source_catalog,
        "source_schema": view.source_schema,
        "source_table": view.source_table,
        "joins": view.joins,
        "filters": view.filters,
        "dimensions": view.dimensions,
        "measures": view.measures,
        "materialization_dimensions": view.materialization_dimensions,
        "refresh_interval_minutes": view.refresh_interval_minutes,
        "materialization_name": view.materialization_name,
        "last_refreshed_at": (
            view.last_refreshed_at.isoformat() if view.last_refreshed_at else None
        ),
        "last_error": view.last_error,
        "owner": view.owner,
        "created_by": view.created_by,
    }