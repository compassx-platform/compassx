"""Metric view persistence and refresh for workspace ontology context."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.metrics.validate import (
    MEASURE_MESSAGE,
    EXPRESSION_MESSAGE,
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

CanSelect = Callable[[str, str, str], bool]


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
    row = db.execute(
        select(OntologyDomainAsset.domain_id).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.asset_kind == "metric_view",
            OntologyDomainAsset.asset_id == view_id,
        )
    ).first()
    if row is None:
        return None
    return str(row[0])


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

    refresh_interval, dimensions, validated_measures = _validate_payload(
        payload, can_select=can_select
    )

    catalog_name = str(payload["catalog_name"])
    schema_name = str(payload["schema_name"])
    name = str(payload["name"])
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

    if domain_id is not None:
        _ensure_domain_asset(db, workspace_id, str(domain_id), view.id)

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


def _ensure_domain_asset(
    db: Session, workspace_id: str, domain_id: str, view_id: str
) -> None:
    existing = db.execute(
        select(OntologyDomainAsset).where(
            OntologyDomainAsset.workspace_id == workspace_id,
            OntologyDomainAsset.domain_id == domain_id,
            OntologyDomainAsset.asset_kind == "metric_view",
            OntologyDomainAsset.asset_id == view_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return
    row = OntologyDomainAsset(
        workspace_id=workspace_id,
        domain_id=domain_id,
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


def refresh_sql(view: OntologyMetricView) -> str:
    return (
        f"CREATE OR REPLACE TABLE {view.materialization_name} AS SELECT 1"
    )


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