"""Copy ontology pages into catalog pages.

Revision ID: 0014_migrate_ontology_pages
Revises: 0013_catalog_pages
Create Date: 2026-12-21
"""
from typing import Sequence, Union
from uuid import uuid4

import json

import sqlalchemy as sa
from alembic import op

revision: str = "0014_migrate_ontology_pages"
down_revision: Union[str, None] = "0013_catalog_pages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _placement(conn, workspace_id: str) -> tuple[str, str] | None:
    catalogs = conn.execute(sa.text("SELECT id, name, all_workspaces FROM catalog_v2_catalogs")).mappings().all()
    if not catalogs:
        return None
    bindings = conn.execute(
        sa.text(
            "SELECT catalog_id, is_default FROM catalog_v2_workspace_bindings "
            "WHERE workspace_id = :ws"
        ),
        {"ws": workspace_id},
    ).mappings().all()
    default_ids = {row["catalog_id"] for row in bindings if row["is_default"]}
    bound_ids = {row["catalog_id"] for row in bindings}
    chosen = None
    for catalog in catalogs:
        if catalog["id"] in default_ids:
            chosen = catalog
            break
    if chosen is None:
        for catalog in catalogs:
            if catalog["all_workspaces"] or catalog["id"] in bound_ids:
                chosen = catalog
                break
    if chosen is None:
        chosen = catalogs[0]
    schema = conn.execute(
        sa.text(
            "SELECT name FROM catalog_v2_schemas "
            "WHERE catalog_id = :cid AND name = 'default'"
        ),
        {"cid": chosen["id"]},
    ).first()
    if schema is None:
        schema = conn.execute(
            sa.text("SELECT name FROM catalog_v2_schemas WHERE catalog_id = :cid"),
            {"cid": chosen["id"]},
        ).first()
    if schema is None:
        return None
    return chosen["name"], schema[0]


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())
    if "ontology_pages" not in tables or "catalog_v2_pages" not in tables:
        return
    from app.catalog.pages.migrate import unique_page_name

    pages = conn.execute(sa.text("SELECT * FROM ontology_pages")).mappings().all()
    used: dict[tuple[str, str], set[str]] = {}
    existing_ids = {
        row[0]
        for row in conn.execute(sa.text("SELECT id FROM catalog_v2_pages")).all()
    }
    for page in pages:
        if page["id"] in existing_ids:
            continue
        placement = _placement(conn, page["workspace_id"])
        if placement is None:
            continue
        catalog_name, schema_name = placement
        key = (catalog_name, schema_name)
        if key not in used:
            used[key] = {
                row[0]
                for row in conn.execute(
                    sa.text(
                        "SELECT name FROM catalog_v2_pages "
                        "WHERE catalog_name = :c AND schema_name = :s"
                    ),
                    {"c": catalog_name, "s": schema_name},
                ).all()
            }
        name = unique_page_name(used[key], page["title"] or "page")
        used[key].add(name)
        conn.execute(
            sa.text(
                """
                INSERT INTO catalog_v2_pages (
                    id, catalog_name, schema_name, name, title, description, body,
                    synonyms, status, owner, created_by, published_at
                ) VALUES (
                    :id, :catalog_name, :schema_name, :name, :title, :description, :body,
                    :synonyms, :status, :owner, :created_by, :published_at
                )
                """
            ),
            {
                "id": page["id"],
                "catalog_name": catalog_name,
                "schema_name": schema_name,
                "name": name,
                "title": page["title"],
                "description": page["description"],
                "body": page["body"],
                "synonyms": json.dumps(page["synonyms"] if page["synonyms"] is not None else []),
                "status": page["status"] or "draft",
                "owner": page["owner_id"],
                "created_by": page["created_by"],
                "published_at": page["published_at"],
            },
        )
        if "ontology_page_assets" in tables:
            assets = conn.execute(
                sa.text("SELECT * FROM ontology_page_assets WHERE page_id = :pid"),
                {"pid": page["id"]},
            ).mappings().all()
            for asset in assets:
                conn.execute(
                    sa.text(
                        """
                        INSERT INTO catalog_v2_page_assets (
                            id, page_id, role, asset_kind, asset_id, external_url
                        ) VALUES (
                            :id, :page_id, :role, :asset_kind, :asset_id, :external_url
                        )
                        """
                    ),
                    {
                        "id": asset["id"] or str(uuid4()),
                        "page_id": page["id"],
                        "role": asset["role"],
                        "asset_kind": asset["asset_kind"],
                        "asset_id": asset["asset_id"],
                        "external_url": asset["external_url"],
                    },
                )


def downgrade() -> None:
    pass
