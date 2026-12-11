"""Catalog secrets and provider secret references.

Revision ID: 0007_catalog_secrets
Revises: 0006_drop_llm_connections
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_catalog_secrets"
down_revision: Union[str, None] = "0006_drop_llm_connections"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "catalog_v2_secrets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("schema_id", sa.String(36), sa.ForeignKey("catalog_v2_schemas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("value_enc", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("schema_id", "name", name="uq_catalog_v2_secret_name"),
    )
    op.create_table(
        "catalog_secret_bindings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("secret_id", sa.String(36), sa.ForeignKey("catalog_v2_secrets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("consumer_type", sa.String(32), nullable=False),
        sa.Column("consumer_id", sa.String(64), nullable=False),
        sa.Column("workspace_id", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("secret_id", "consumer_type", "consumer_id", name="uq_catalog_secret_binding_consumer"),
    )
    op.execute("ALTER TABLE ai_providers ADD COLUMN IF NOT EXISTS secret_ref VARCHAR(800);")


def downgrade() -> None:
    op.execute("ALTER TABLE ai_providers DROP COLUMN IF EXISTS secret_ref;")
    op.drop_table("catalog_secret_bindings")
    op.drop_table("catalog_v2_secrets")
