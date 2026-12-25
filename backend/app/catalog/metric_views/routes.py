"""HTTP routes for catalog metric views."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.catalog.metric_views.errors import MetricViewYamlError
from app.catalog.metric_views.service import (
    create_metric_view,
    get_metric_view,
    list_metric_views,
    payload,
    update_metric_view,
)
from app.database import get_account_db
from app.governance.dependencies import Guard, get_guard
from app.governance.privileges import Privilege
from app.governance.securable import Securable
from app.dependencies import get_current_user

router = APIRouter(prefix="/api/v1/catalog", tags=["Catalog Metric Views"])


class MetricViewCreate(BaseModel):
    name: str
    yaml_definition: str | None = None
    description: str | None = None
    source_catalog: str | None = None
    source_schema: str | None = None
    source_table: str | None = None


class MetricViewUpdate(BaseModel):
    yaml_definition: str
    description: str | None = None


class PreviewBody(BaseModel):
    kind: str
    name: str


def _can_select(guard: Guard):
    def _inner(catalog: str, schema: str, table: str) -> bool:
        return guard.can(Privilege.SELECT, Securable.table(catalog, schema, table))

    return _inner


def _owner_id(user: dict) -> str:
    return str(user.get("id") or user.get("email") or "unknown")


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views")
def list_views(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    rows = list_metric_views(db, catalog_name, schema_name)
    visible = guard.filter(
        Privilege.BROWSE,
        rows,
        lambda row: Securable.metric_view(catalog_name, schema_name, row.name),
    )
    return [payload(row) for row in visible]


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views", status_code=201)
def create_view(
    catalog_name: str,
    schema_name: str,
    body: MetricViewCreate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
    user: dict = Depends(get_current_user),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        view = create_metric_view(
            db,
            catalog_name=catalog_name,
            schema_name=schema_name,
            name=body.name,
            yaml_definition=body.yaml_definition,
            source_catalog=body.source_catalog,
            source_schema=body.source_schema,
            source_table=body.source_table,
            owner=_owner_id(user),
            can_select=_can_select(guard),
            description=body.description,
        )
        guard.claim_ownership(Securable.metric_view(catalog_name, schema_name, view.name))
        db.commit()
        db.refresh(view)
        return payload(view)
    except MetricViewYamlError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=exc.sentence) from exc


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}")
def read_view(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.BROWSE, Securable.metric_view(catalog_name, schema_name, view_name))
    return payload(view)


@router.put("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}")
def save_view(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    body: MetricViewUpdate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.EDIT, Securable.metric_view(catalog_name, schema_name, view_name))
    try:
        update_metric_view(
            db,
            view,
            yaml_definition=body.yaml_definition,
            description=body.description,
            can_select=_can_select(guard),
        )
        db.commit()
        db.refresh(view)
        return payload(view)
    except MetricViewYamlError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=exc.sentence) from exc


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}", status_code=204)
def drop_view(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.MANAGE, Securable.metric_view(catalog_name, schema_name, view_name))
    db.delete(view)
    db.commit()
    return None


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}/lineage")
def view_lineage(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml, source_tables

    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.BROWSE, Securable.metric_view(catalog_name, schema_name, view_name))
    doc = parse_metric_view_yaml(view.yaml_definition)
    sources = [
        {"catalog": c, "schema": s, "name": n, "kind": "table"}
        for c, s, n in source_tables(doc)
    ]
    return {"sources": sources, "downstream": []}


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}/preview")
def preview_view(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    body: PreviewBody,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.BROWSE, Securable.metric_view(catalog_name, schema_name, view_name))
    if body.kind == "measure":
        sql = (
            f"SELECT MEASURE({body.name}) FROM {catalog_name}.{schema_name}.{view_name}"
        )
    else:
        sql = (
            f"SELECT {body.name} FROM {catalog_name}.{schema_name}.{view_name} "
            f"GROUP BY ALL LIMIT 20"
        )
    return {"sql": sql}


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/metric-views/{view_name}/refresh")
def refresh_view(
    catalog_name: str,
    schema_name: str,
    view_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    from datetime import datetime, timezone

    view = get_metric_view(db, catalog_name, schema_name, view_name)
    if view is None:
        raise HTTPException(status_code=404, detail="That metric view is not in this workspace.")
    guard.require(Privilege.EDIT, Securable.metric_view(catalog_name, schema_name, view_name))
    view.last_refreshed_at = datetime.now(timezone.utc)
    view.last_refresh_error = None
    db.commit()
    return payload(view)
