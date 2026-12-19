"""Workspace-scoped ontology context tables.

Revision ID: 0010_workspace_ontology
Revises: 0009_managed_postgres_table_type
Create Date: 2026-12-17
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_workspace_ontology"
down_revision: Union[str, None] = "0009_managed_postgres_table_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_JSON_LIST_DEFAULT = sa.text("'[]'::json")


def upgrade() -> None:
    op.create_table(
        "ontology_domains",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("parent_id", sa.String(36), nullable=True),
        sa.Column("name", sa.String(63), nullable=False),
        sa.Column("display_name", sa.String(80), nullable=True),
        sa.Column("subtitle", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("technical_owner_id", sa.String(36), nullable=True),
        sa.Column("business_owner_id", sa.String(36), nullable=True),
        sa.Column("is_general", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_foreign_key(
        "fk_ontology_domains_parent_id",
        "ontology_domains",
        "ontology_domains",
        ["parent_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_table(
        "ontology_domain_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column(
            "domain_id",
            sa.String(36),
            sa.ForeignKey("ontology_domains.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("asset_kind", sa.String(32), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=False),
        sa.UniqueConstraint("domain_id", "asset_kind", "asset_id", name="uq_ontology_domain_asset"),
    )

    op.create_table(
        "ontology_pages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column(
            "domain_id",
            sa.String(36),
            sa.ForeignKey("ontology_domains.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("synonyms", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("owner_id", sa.String(36), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "ontology_page_assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column(
            "page_id",
            sa.String(36),
            sa.ForeignKey("ontology_pages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("asset_kind", sa.String(32), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=True),
        sa.Column("external_url", sa.Text(), nullable=True),
    )

    op.create_table(
        "ontology_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("principal_id", sa.String(36), nullable=False),
        sa.Column("permission", sa.String(32), nullable=False),
        sa.Column("domain_id", sa.String(36), nullable=True),
    )

    op.create_table(
        "ontology_certifications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("asset_kind", sa.String(32), nullable=False),
        sa.Column("asset_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.UniqueConstraint("workspace_id", "asset_kind", "asset_id", name="uq_ontology_certification"),
    )

    op.create_table(
        "ontology_metric_views",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("catalog_name", sa.String(255), nullable=False),
        sa.Column("schema_name", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_catalog", sa.String(255), nullable=False),
        sa.Column("source_schema", sa.String(255), nullable=False),
        sa.Column("source_table", sa.String(255), nullable=False),
        sa.Column("joins", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column("filters", sa.Text(), nullable=True),
        sa.Column("dimensions", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column("measures", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column(
            "materialization_dimensions",
            sa.JSON(),
            nullable=False,
            server_default=_JSON_LIST_DEFAULT,
        ),
        sa.Column("refresh_interval_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("materialization_name", sa.String(765), nullable=False),
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "workspace_id", "catalog_name", "schema_name", "name", name="uq_ontology_metric_view"
        ),
    )

    op.create_table(
        "ontology_feedback",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), nullable=False),
        sa.Column("session_id", sa.String(64), nullable=False),
        sa.Column("user_id", sa.String(255), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("retrieved", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column("cited", sa.JSON(), nullable=False, server_default=_JSON_LIST_DEFAULT),
        sa.Column("useful", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_index(
        "uq_ontology_domain_sibling_child",
        "ontology_domains",
        ["workspace_id", "parent_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("parent_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ontology_domain_sibling_root",
        "ontology_domains",
        ["workspace_id", sa.text("lower(name)")],
        unique=True,
        postgresql_where=sa.text("parent_id IS NULL"),
    )
    op.create_index("ix_ontology_domains_parent_id", "ontology_domains", ["parent_id"])

    op.create_index("ix_ontology_domain_assets_domain_id", "ontology_domain_assets", ["domain_id"])

    op.create_index("ix_ontology_pages_domain_id", "ontology_pages", ["domain_id"])
    op.create_index("ix_ontology_pages_workspace_id", "ontology_pages", ["workspace_id"])

    op.create_index(
        "uq_ontology_page_asset",
        "ontology_page_assets",
        ["page_id", "role", "asset_kind", "asset_id"],
        unique=True,
        postgresql_where=sa.text("asset_id IS NOT NULL"),
    )
    op.create_index("ix_ontology_page_assets_page_id", "ontology_page_assets", ["page_id"])

    op.create_index(
        "uq_ontology_grant_domain",
        "ontology_grants",
        ["workspace_id", "principal_id", "permission", "domain_id"],
        unique=True,
        postgresql_where=sa.text("domain_id IS NOT NULL"),
    )
    op.create_index(
        "uq_ontology_grant_workspace",
        "ontology_grants",
        ["workspace_id", "principal_id", "permission"],
        unique=True,
        postgresql_where=sa.text("domain_id IS NULL"),
    )

    op.create_index("ix_ontology_feedback_workspace_id", "ontology_feedback", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_ontology_feedback_workspace_id", table_name="ontology_feedback")
    op.drop_table("ontology_feedback")
    op.drop_table("ontology_certifications")
    op.drop_index("uq_ontology_grant_workspace", table_name="ontology_grants")
    op.drop_index("uq_ontology_grant_domain", table_name="ontology_grants")
    op.drop_table("ontology_grants")
    op.drop_index("ix_ontology_page_assets_page_id", table_name="ontology_page_assets")
    op.drop_index("uq_ontology_page_asset", table_name="ontology_page_assets")
    op.drop_table("ontology_page_assets")
    op.drop_index("ix_ontology_pages_workspace_id", table_name="ontology_pages")
    op.drop_index("ix_ontology_pages_domain_id", table_name="ontology_pages")
    op.drop_table("ontology_pages")
    op.drop_index("ix_ontology_domain_assets_domain_id", table_name="ontology_domain_assets")
    op.drop_table("ontology_domain_assets")
    op.drop_table("ontology_metric_views")
    op.drop_index("ix_ontology_domains_parent_id", table_name="ontology_domains")
    op.drop_index("uq_ontology_domain_sibling_root", table_name="ontology_domains")
    op.drop_index("uq_ontology_domain_sibling_child", table_name="ontology_domains")
    op.drop_constraint("fk_ontology_domains_parent_id", "ontology_domains", type_="foreignkey")
    op.drop_table("ontology_domains")