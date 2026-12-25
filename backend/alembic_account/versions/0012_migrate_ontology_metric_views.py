"""Copy ontology metric views into catalog metric views.

Revision ID: 0012_migrate_ontology_metric_views
Revises: 0011_catalog_metric_views
Create Date: 2026-12-19
"""
from typing import Sequence, Union
from uuid import uuid4

import sqlalchemy as sa
from alembic import op

revision: str = "0012_migrate_ontology_metric_views"
down_revision: Union[str, None] = "0011_catalog_metric_views"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if "ontology_metric_views" not in inspector.get_table_names():
        return
    rows = conn.execute(sa.text("SELECT * FROM ontology_metric_views")).mappings().all()
    from app.catalog.metric_views.migrate import ontology_row_to_yaml

    for row in rows:
        exists = conn.execute(
            sa.text(
                "SELECT 1 FROM catalog_v2_metric_views "
                "WHERE catalog_name = :c AND schema_name = :s AND name = :n"
            ),
            {"c": row["catalog_name"], "s": row["schema_name"], "n": row["name"]},
        ).first()
        if exists:
            continue
        yaml_definition = ontology_row_to_yaml(row)
        conn.execute(
            sa.text(
                """
                INSERT INTO catalog_v2_metric_views (
                    id, catalog_name, schema_name, name, description, yaml_definition,
                    compiled_ok, owner, created_by
                ) VALUES (
                    :id, :catalog_name, :schema_name, :name, :description, :yaml_definition,
                    true, :owner, :created_by
                )
                """
            ),
            {
                "id": str(uuid4()),
                "catalog_name": row["catalog_name"],
                "schema_name": row["schema_name"],
                "name": row["name"],
                "description": row["description"],
                "yaml_definition": yaml_definition,
                "owner": row["owner"],
                "created_by": row["created_by"],
            },
        )


def downgrade() -> None:
    pass
