"""Catalog pages as first-class governed objects.

Revision ID: 0013_catalog_pages
Revises: 0012_migrate_ontology_metric_views
Create Date: 2026-12-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_catalog_pages"
down_revision: Union[str, None] = "0012_migrate_ontology_metric_views"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalog_v2_pages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("catalog_name", sa.String(255), nullable=False),
        sa.Column("schema_name", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("synonyms", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "catalog_name", "schema_name", "name", name="uq_catalog_v2_page_name"
        ),
    )
    op.create_table(
        "catalog_v2_page_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("page_id", sa.String(36), sa.ForeignKey("catalog_v2_pages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("asset_kind", sa.String(32), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=True),
        sa.Column("external_url", sa.Text(), nullable=True),
        sa.UniqueConstraint(
            "page_id", "role", "asset_kind", "asset_id", name="uq_catalog_v2_page_asset"
        ),
    )


def downgrade() -> None:
    op.drop_table("catalog_v2_page_assets")
    op.drop_table("catalog_v2_pages")
