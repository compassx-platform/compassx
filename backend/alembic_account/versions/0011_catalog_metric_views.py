"""Catalog metric views as first-class governed objects.

Revision ID: 0011_catalog_metric_views
Revises: 0010_workspace_ontology
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_catalog_metric_views"
down_revision: Union[str, None] = "0010_workspace_ontology"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalog_v2_metric_views",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("catalog_name", sa.String(255), nullable=False),
        sa.Column("schema_name", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("yaml_definition", sa.Text(), nullable=False),
        sa.Column("compiled_ok", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("compile_error", sa.Text(), nullable=True),
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_refresh_error", sa.Text(), nullable=True),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "catalog_name", "schema_name", "name", name="uq_catalog_v2_metric_view_name"
        ),
    )


def downgrade() -> None:
    op.drop_table("catalog_v2_metric_views")
