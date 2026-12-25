"""Persist catalog metric views."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.metric_views.compile import compile_metric_view
from app.catalog.metric_views.errors import (
    EXISTS_MESSAGE,
    NAME_MESSAGE,
    SELECT_SOURCE_MESSAGE,
    MetricViewYamlError,
)
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml, source_tables
from app.catalog.models import (
    CatalogWorkspaceBinding,
    UnifiedCatalog,
    UnifiedCatalogMetricView,
    UnifiedCatalogSchema,
    UnifiedCatalogTable,
)

_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")
CanSelect = Callable[[str, str, str], bool]


def default_yaml_for_table(
    catalog: str, schema: str, table: str, columns: list[str]
) -> str:
    lines = [
        'version: "1.1"',
        f"source: {catalog}.{schema}.{table}",
        "fields:",
    ]
    for column in columns:
        lines.append(f"  - name: {column}")
        lines.append(f"    expr: source.{column}")
    lines.extend([
        "measures:",
        "  - name: count",
        "    expr: COUNT(*)",
    ])
    return "\n".join(lines) + "\n"


def validate_name(name: str) -> str:
    stripped = (name or "").strip()
    if not _IDENT.match(stripped):
        raise MetricViewYamlError(NAME_MESSAGE)
    return stripped


def payload(view: UnifiedCatalogMetricView) -> dict[str, Any]:
    doc = None
    try:
        parsed = parse_metric_view_yaml(view.yaml_definition)
        doc = {
            "fields": [item.__dict__ for item in parsed.fields],
            "measures": [item.__dict__ for item in parsed.measures],
            "source": (
                ".".join(parsed.source_table) if parsed.source_table else parsed.source_sql
            ),
        }
    except MetricViewYamlError:
        doc = None
    return {
        "id": view.id,
        "catalog_name": view.catalog_name,
        "schema_name": view.schema_name,
        "name": view.name,
        "description": view.description,
        "yaml_definition": view.yaml_definition,
        "compiled_ok": view.compiled_ok,
        "compile_error": view.compile_error,
        "last_refreshed_at": view.last_refreshed_at.isoformat() if view.last_refreshed_at else None,
        "last_refresh_error": view.last_refresh_error,
        "owner": view.owner,
        "created_by": view.created_by,
        "fields": (doc or {}).get("fields") or [],
        "measures": (doc or {}).get("measures") or [],
        "source": (doc or {}).get("source"),
    }


def _schema_row(db: Session, catalog_name: str, schema_name: str) -> UnifiedCatalogSchema:
    catalog = db.execute(
        select(UnifiedCatalog).where(UnifiedCatalog.name == catalog_name)
    ).scalar_one_or_none()
    if catalog is None:
        raise MetricViewYamlError("That catalog is not available.")
    schema = db.execute(
        select(UnifiedCatalogSchema).where(
            UnifiedCatalogSchema.catalog_id == catalog.id,
            UnifiedCatalogSchema.name == schema_name,
        )
    ).scalar_one_or_none()
    if schema is None:
        raise MetricViewYamlError("That schema is not available.")
    return schema


def _name_taken(db: Session, catalog_name: str, schema_name: str, name: str) -> bool:
    existing_view = db.execute(
        select(UnifiedCatalogMetricView.id).where(
            UnifiedCatalogMetricView.catalog_name == catalog_name,
            UnifiedCatalogMetricView.schema_name == schema_name,
            UnifiedCatalogMetricView.name == name,
        )
    ).scalar_one_or_none()
    if existing_view:
        return True
    schema = _schema_row(db, catalog_name, schema_name)
    existing_table = db.execute(
        select(UnifiedCatalogTable.id).where(
            UnifiedCatalogTable.schema_id == schema.id,
            UnifiedCatalogTable.name == name,
        )
    ).scalar_one_or_none()
    return existing_table is not None


def _compile_into(view: UnifiedCatalogMetricView) -> None:
    try:
        doc = parse_metric_view_yaml(view.yaml_definition)
        compile_metric_view(view.catalog_name, view.schema_name, view.name, doc)
        view.compiled_ok = True
        view.compile_error = None
    except MetricViewYamlError as exc:
        view.compiled_ok = False
        view.compile_error = exc.sentence
        raise


def _require_source_select(doc_yaml: str, can_select: CanSelect) -> None:
    doc = parse_metric_view_yaml(doc_yaml)
    for catalog, schema, table in source_tables(doc):
        if not can_select(catalog, schema, table):
            raise MetricViewYamlError(SELECT_SOURCE_MESSAGE)


def create_metric_view(
    db: Session,
    *,
    catalog_name: str,
    schema_name: str,
    name: str,
    yaml_definition: str | None,
    source_catalog: str | None,
    source_schema: str | None,
    source_table: str | None,
    owner: str,
    can_select: CanSelect,
    description: str | None = None,
) -> UnifiedCatalogMetricView:
    name = validate_name(name)
    _schema_row(db, catalog_name, schema_name)
    if _name_taken(db, catalog_name, schema_name, name):
        raise MetricViewYamlError(EXISTS_MESSAGE)

    yaml_text = yaml_definition
    if not yaml_text:
        if not (source_catalog and source_schema and source_table):
            raise MetricViewYamlError("Choose a source table.")
        table_schema = _schema_row(db, source_catalog, source_schema)
        table = db.execute(
            select(UnifiedCatalogTable).where(
                UnifiedCatalogTable.schema_id == table_schema.id,
                UnifiedCatalogTable.name == source_table,
            )
        ).scalar_one_or_none()
        columns = [col.name for col in (table.columns if table is not None else [])]
        yaml_text = default_yaml_for_table(source_catalog, source_schema, source_table, columns)

    _require_source_select(yaml_text, can_select)
    view = UnifiedCatalogMetricView(
        catalog_name=catalog_name,
        schema_name=schema_name,
        name=name,
        description=description,
        yaml_definition=yaml_text,
        owner=owner,
        created_by=owner,
    )
    _compile_into(view)
    db.add(view)
    db.flush()
    return view


def update_metric_view(
    db: Session,
    view: UnifiedCatalogMetricView,
    *,
    yaml_definition: str,
    description: str | None,
    can_select: CanSelect,
) -> UnifiedCatalogMetricView:
    _require_source_select(yaml_definition, can_select)
    view.yaml_definition = yaml_definition
    if description is not None:
        view.description = description
    view.updated_at = datetime.now(timezone.utc)
    _compile_into(view)
    db.flush()
    return view


def get_metric_view(
    db: Session, catalog_name: str, schema_name: str, name: str
) -> UnifiedCatalogMetricView | None:
    return db.execute(
        select(UnifiedCatalogMetricView).where(
            UnifiedCatalogMetricView.catalog_name == catalog_name,
            UnifiedCatalogMetricView.schema_name == schema_name,
            UnifiedCatalogMetricView.name == name,
        )
    ).scalar_one_or_none()


def list_metric_views(
    db: Session, catalog_name: str, schema_name: str
) -> list[UnifiedCatalogMetricView]:
    return list(
        db.execute(
            select(UnifiedCatalogMetricView).where(
                UnifiedCatalogMetricView.catalog_name == catalog_name,
                UnifiedCatalogMetricView.schema_name == schema_name,
            )
        ).scalars()
    )


def visible_catalog_names(db: Session, workspace_id: str | None) -> set[str]:
    catalogs = list(db.execute(select(UnifiedCatalog)).scalars())
    if not workspace_id:
        return {c.name for c in catalogs}
    bound_ids = {
        row.catalog_id
        for row in db.execute(
            select(CatalogWorkspaceBinding).where(
                CatalogWorkspaceBinding.workspace_id == workspace_id
            )
        ).scalars()
    }
    names = set()
    for catalog in catalogs:
        if catalog.all_workspaces or catalog.id in bound_ids:
            names.add(catalog.name)
    return names


def workspace_metric_views(
    db: Session, workspace_id: str | None
) -> list[UnifiedCatalogMetricView]:
    names = visible_catalog_names(db, workspace_id)
    if not names:
        return []
    return list(
        db.execute(
            select(UnifiedCatalogMetricView).where(
                UnifiedCatalogMetricView.catalog_name.in_(names)
            )
        ).scalars()
    )


def workspace_model_files(db: Session, workspace_id: str | None) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    for view in workspace_metric_views(db, workspace_id):
        if not view.compiled_ok:
            continue
        doc = parse_metric_view_yaml(view.yaml_definition)
        files.extend(compile_metric_view(view.catalog_name, view.schema_name, view.name, doc))
    return files


def workspace_schema_version(db: Session, workspace_id: str | None) -> str:
    parts = [
        f"{view.id}:{view.updated_at.isoformat() if view.updated_at else ''}"
        for view in workspace_metric_views(db, workspace_id)
    ]
    return hashlib.sha256("|".join(sorted(parts)).encode("utf-8")).hexdigest()
