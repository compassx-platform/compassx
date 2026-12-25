"""Persist, rebuild, and read learned ontology snippets."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.orm import Session, joinedload

from app.governance.privileges import Privilege
from app.governance.securable import Securable
from app.ontology.models.ontology import OntologyAssetOpen, OntologyNode, OntologySnippet
from app.ontology.snippets.text import compose_snippet, table_structural

logger = logging.getLogger(__name__)

SNIPPET_CAP = 200


@dataclass
class AssetRecord:
    kind: str
    catalog_name: str
    schema_name: str
    asset_name: str
    updated_at: datetime | None
    described: str | None
    structural: str

    @property
    def full_name(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.{self.asset_name}"

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.kind, self.catalog_name, self.schema_name, self.asset_name)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def privilege_for(kind: str) -> Privilege:
    if kind == "query":
        return Privilege.SELECT
    return Privilege.BROWSE


def securable_for(kind: str, catalog: str, schema: str, name: str) -> Securable:
    builders = {
        "table": Securable.table,
        "notebook": Securable.notebook,
        "dashboard": Securable.dashboard,
        "query": Securable.query,
        "page": Securable.page,
        "metric_view": Securable.metric_view,
    }
    builder = builders.get(kind)
    if builder is None:
        raise KeyError(kind)
    return builder(catalog, schema, name)


def source_asset_key(properties: object) -> tuple[str, str, str, str] | None:
    if not isinstance(properties, dict):
        return None
    src = properties.get("source_asset")
    if not isinstance(src, dict):
        return None
    kind = src.get("kind")
    catalog = src.get("catalog")
    schema = src.get("schema")
    name = src.get("name")
    parts = (kind, catalog, schema, name)
    if not all(isinstance(part, str) and part for part in parts):
        return None
    return kind, catalog, schema, name


def rebuild_snippets(
    db: Session,
    records: list[AssetRecord],
    build=compose_snippet,
    loaded_kinds: set[str] | None = None,
) -> None:
    """Upsert one snippet per record and drop snippets whose asset is gone.

    A record that raises is skipped. Its previous snippet stays until a later
    pass succeeds or the asset disappears from ``records``. Kinds omitted from
    ``loaded_kinds`` are left untouched, so a failed catalog read does not
    wipe that kind.
    """
    kept: set[tuple[str, str, str, str]] = set()
    failed: set[tuple[str, str, str, str]] = set()
    for record in records:
        try:
            body, origin = build(record.described, record.structural)
            _upsert(db, record, body, origin)
            kept.add(record.key)
        except Exception:
            logger.exception(
                "ontology snippet skipped %s %s",
                record.kind,
                record.full_name,
            )
            failed.add(record.key)
    for row in db.query(OntologySnippet).all():
        if loaded_kinds is not None and row.asset_kind not in loaded_kinds:
            continue
        key = (row.asset_kind, row.catalog_name, row.schema_name, row.asset_name)
        if key not in kept and key not in failed:
            db.delete(row)
    db.commit()


def _upsert(db: Session, record: AssetRecord, body: str, origin: str) -> None:
    row = (
        db.query(OntologySnippet)
        .filter_by(
            asset_kind=record.kind,
            catalog_name=record.catalog_name,
            schema_name=record.schema_name,
            asset_name=record.asset_name,
        )
        .first()
    )
    if row is None:
        row = OntologySnippet(
            id=str(uuid.uuid4()),
            asset_kind=record.kind,
            catalog_name=record.catalog_name,
            schema_name=record.schema_name,
            asset_name=record.asset_name,
        )
        db.add(row)
    row.full_name = record.full_name
    row.title = record.asset_name
    row.body = body
    row.origin = origin
    row.source_updated_at = record.updated_at
    row.built_at = _now()


def record_open(db: Session, kind: str, catalog: str, schema: str, name: str) -> None:
    row = (
        db.query(OntologyAssetOpen)
        .filter_by(
            asset_kind=kind,
            catalog_name=catalog,
            schema_name=schema,
            asset_name=name,
        )
        .first()
    )
    if row is None:
        row = OntologyAssetOpen(
            id=str(uuid.uuid4()),
            asset_kind=kind,
            catalog_name=catalog,
            schema_name=schema,
            asset_name=name,
            open_count=0,
        )
        db.add(row)
    row.open_count = int(row.open_count or 0) + 1
    row.last_opened_at = _now()
    db.commit()


def list_snippets(db: Session, q: str | None, can) -> list[dict]:
    """Return at most 200 snippets the caller can open, ranked for the side list."""
    opens = {
        (row.asset_kind, row.catalog_name, row.schema_name, row.asset_name): row
        for row in db.query(OntologyAssetOpen).all()
    }
    links: dict[tuple[str, str, str, str], list[str]] = {}
    for node in db.query(OntologyNode).filter_by(graph_id="default").all():
        key = source_asset_key(node.properties)
        if key is not None:
            links.setdefault(key, []).append(node.id)

    needle = (q or "").strip().lower()
    ranked: list[dict] = []
    for snippet in db.query(OntologySnippet).all():
        if not can(
            privilege_for(snippet.asset_kind),
            snippet.catalog_name,
            snippet.schema_name,
            snippet.asset_name,
            snippet.asset_kind,
        ):
            continue
        if needle and needle not in snippet.title.lower() and needle not in snippet.full_name.lower() and needle not in snippet.body.lower():
            continue
        key = (snippet.asset_kind, snippet.catalog_name, snippet.schema_name, snippet.asset_name)
        opened = opens.get(key)
        node_ids = sorted(links.get(key, []))
        ranked.append(
            {
                "asset_kind": snippet.asset_kind,
                "full_name": snippet.full_name,
                "title": snippet.title,
                "body": snippet.body,
                "origin": snippet.origin,
                "open_count": int(opened.open_count) if opened is not None else 0,
                "last_opened_at": opened.last_opened_at if opened is not None else None,
                "source_updated_at": snippet.source_updated_at,
                "built_at": snippet.built_at,
                "defined_in_graph": bool(node_ids),
                "linked_node_id": node_ids[0] if node_ids else None,
            }
        )

    def sort_key(row: dict):
        updated = row["source_updated_at"]
        stamp = updated.timestamp() if updated is not None else 0
        return (
            1 if row["defined_in_graph"] else 0,
            -row["open_count"],
            -stamp,
            0 if row["origin"] == "described" else 1,
            row["full_name"],
        )

    ranked.sort(key=sort_key)
    return ranked[:SNIPPET_CAP]


def load_catalog_assets(db: Session) -> tuple[list[AssetRecord], set[str]]:
    records: list[AssetRecord] = []
    loaded: set[str] = set()
    loaders = (
        ("table", _load_tables),
        ("query", _load_queries),
        ("dashboard", _load_dashboards),
        ("notebook", _load_notebooks),
    )
    for kind, loader in loaders:
        try:
            batch = loader(db)
        except Exception:
            logger.exception("ontology snippet load failed for %s", kind)
            continue
        loaded.add(kind)
        records.extend(batch)
    return records, loaded


def rebuild_from_catalog(db: Session) -> None:
    records, loaded = load_catalog_assets(db)
    rebuild_snippets(db, records, loaded_kinds=loaded)


def _load_tables(db: Session) -> list[AssetRecord]:
    from app.catalog.models import UnifiedCatalogSchema, UnifiedCatalogTable

    rows = (
        db.query(UnifiedCatalogTable)
        .options(
            joinedload(UnifiedCatalogTable.schema).joinedload(UnifiedCatalogSchema.catalog),
            joinedload(UnifiedCatalogTable.columns),
        )
        .all()
    )
    out: list[AssetRecord] = []
    for row in rows:
        try:
            schema = row.schema
            catalog = schema.catalog if schema is not None else None
            if schema is None or catalog is None:
                continue
            columns = sorted(row.columns or [], key=lambda column: column.ordinal)
            names = [column.name for column in columns]
            full_name = f"{catalog.name}.{schema.name}.{row.name}"
            out.append(
                AssetRecord(
                    kind="table",
                    catalog_name=catalog.name,
                    schema_name=schema.name,
                    asset_name=row.name,
                    updated_at=row.updated_at,
                    described=row.description,
                    structural=table_structural(full_name, names),
                )
            )
        except Exception:
            logger.exception("ontology snippet skipped a table")
    return out


def _load_queries(db: Session) -> list[AssetRecord]:
    from app.catalog.models import UnifiedCatalogQuery

    out: list[AssetRecord] = []
    for row in db.query(UnifiedCatalogQuery).all():
        try:
            full_name = row.full_name or f"{row.catalog_name}.{row.schema_name}.{row.name}"
            out.append(
                AssetRecord(
                    kind="query",
                    catalog_name=row.catalog_name,
                    schema_name=row.schema_name,
                    asset_name=row.name,
                    updated_at=row.updated_at,
                    described=row.description,
                    structural=row.sql_text or f"Query {full_name}.",
                )
            )
        except Exception:
            logger.exception("ontology snippet skipped a query")
    return out


def _load_dashboards(db: Session) -> list[AssetRecord]:
    from app.catalog.models import UnifiedCatalogDashboard

    out: list[AssetRecord] = []
    for row in db.query(UnifiedCatalogDashboard).all():
        try:
            full_name = row.full_name or f"{row.catalog_name}.{row.schema_name}.{row.name}"
            out.append(
                AssetRecord(
                    kind="dashboard",
                    catalog_name=row.catalog_name,
                    schema_name=row.schema_name,
                    asset_name=row.name,
                    updated_at=row.updated_at,
                    described=row.comment,
                    structural=f"Dashboard {full_name}.",
                )
            )
        except Exception:
            logger.exception("ontology snippet skipped a dashboard")
    return out


def _load_notebooks(db: Session) -> list[AssetRecord]:
    from app.catalog.models import UnifiedCatalogNotebook

    out: list[AssetRecord] = []
    for row in db.query(UnifiedCatalogNotebook).all():
        try:
            full_name = row.full_name or f"{row.catalog_name}.{row.schema_name}.{row.name}"
            out.append(
                AssetRecord(
                    kind="notebook",
                    catalog_name=row.catalog_name,
                    schema_name=row.schema_name,
                    asset_name=row.name,
                    updated_at=row.updated_at,
                    described=row.comment,
                    structural=f"Notebook {full_name}.",
                )
            )
        except Exception:
            logger.exception("ontology snippet skipped a notebook")
    return out
