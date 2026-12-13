from __future__ import annotations

from app.catalog.managed_postgres.names import normalize_name
from app.catalog.managed_postgres.sql import ColumnSpec
from app.catalog.managed_postgres.store import ManagedPostgres
from app.catalog.models import CatalogTableType, UnifiedCatalog, UnifiedCatalogColumn, UnifiedCatalogSchema, UnifiedCatalogTable
from app.catalog.runtime import _current_actor


def _store(store: ManagedPostgres | None) -> ManagedPostgres:
    return store or ManagedPostgres()


def create_managed_catalog(db, body, user: dict, store: ManagedPostgres | None = None) -> UnifiedCatalog:
    managed = _store(store)
    name = normalize_name(body.name)
    existing = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == name).first()
    if existing:
        raise ValueError(f"Catalog with name '{name}' already exists.")
    managed.create_database(name)
    catalog = UnifiedCatalog(
        name=name,
        description=body.description,
        catalog_type="managed_postgres",
        connection_id=None,
        database_name=name,
        created_by=user.get("email", "system"),
    )
    db.add(catalog)
    try:
        db.commit()
        db.refresh(catalog)
    except Exception as exc:
        db.rollback()
        try:
            managed.drop_database(name)
        except Exception:
            pass
        raise RuntimeError("Failed to save the managed catalog.") from exc
    return catalog


def create_managed_schema(db, catalog: UnifiedCatalog, body, user: dict, store: ManagedPostgres | None = None) -> UnifiedCatalogSchema:
    managed = _store(store)
    name = normalize_name(body.name)
    existing = (
        db.query(UnifiedCatalogSchema)
        .filter(UnifiedCatalogSchema.catalog_id == catalog.id, UnifiedCatalogSchema.name == name)
        .first()
    )
    if existing:
        raise ValueError(f"Schema with name '{name}' already exists in catalog '{catalog.name}'.")
    managed.create_schema(catalog.database_name, name)
    schema = UnifiedCatalogSchema(
        catalog_id=catalog.id,
        name=name,
        description=body.description,
        created_by=_current_actor(user),
    )
    db.add(schema)
    try:
        db.commit()
        db.refresh(schema)
    except Exception as exc:
        db.rollback()
        try:
            managed.drop_schema(catalog.database_name, name)
        except Exception:
            pass
        raise RuntimeError("Failed to save the managed schema.") from exc
    return schema


def create_managed_table(db, catalog: UnifiedCatalog, schema: UnifiedCatalogSchema, body, user: dict, search_index=None, store: ManagedPostgres | None = None) -> UnifiedCatalogTable:
    managed = _store(store)
    table_name = normalize_name(body.name)
    existing = (
        db.query(UnifiedCatalogTable)
        .filter(UnifiedCatalogTable.schema_id == schema.id, UnifiedCatalogTable.name == table_name)
        .first()
    )
    if existing:
        raise ValueError(f"Table '{table_name}' already exists in schema '{schema.name}'.")
    columns = [
        ColumnSpec(
            name=column.name,
            data_type=column.data_type,
            nullable=column.nullable,
            dimension=column.dimension,
            similarity_index=column.similarity_index,
        )
        for column in (body.columns or [])
    ]
    managed.apply_table(catalog.database_name, schema.name, table_name, columns)
    actor = _current_actor(user)
    table = UnifiedCatalogTable(
        schema_id=schema.id,
        name=table_name,
        description=body.description,
        table_type=CatalogTableType.MANAGED_POSTGRES,
        source_database=catalog.database_name,
        pg_schema=schema.name,
        pg_table=table_name,
        connection_id=None,
        file_format="postgres",
        owner=actor,
        created_by=actor,
    )
    db.add(table)
    try:
        db.flush()
        for ordinal, column in enumerate(columns):
            props = {}
            if (column.data_type or "").strip().lower() == "vector":
                props = {
                    "dimension": column.dimension,
                    "similarity_index": (column.similarity_index or "").strip().lower(),
                }
            db.add(
                UnifiedCatalogColumn(
                    table_id=table.id,
                    name=normalize_name(column.name),
                    data_type=column.data_type,
                    nullable=column.nullable,
                    ordinal=ordinal,
                    properties=props,
                )
            )
        db.commit()
        db.refresh(table)
    except Exception as exc:
        db.rollback()
        try:
            managed.drop_table(catalog.database_name, schema.name, table_name)
        except Exception:
            pass
        raise RuntimeError("Failed to save the managed table.") from exc
    if search_index is not None:
        try:
            search_index.enqueue(
                db,
                object_type="table",
                source_object_id=table.id,
                catalog_name=catalog.name,
                schema_name=schema.name,
                object_name=table.name,
                description=table.description,
                content_summary=None,
            )
            db.commit()
        except Exception:
            db.rollback()
    return table
