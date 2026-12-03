"""Drop the legacy LLM connections table.

Chat and agents resolve models from the AI Gateway. Provider keys, model
names, and reply limits live on ai_providers and ai_model_endpoints.

Revision ID: 0006_drop_llm_connections
Revises: 0005_catalog_registered_models
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_drop_llm_connections"
down_revision: Union[str, None] = "0005_catalog_registered_models"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS workspaces DROP COLUMN IF EXISTS fallback_llm_connection_id")
    op.execute("DROP TABLE IF EXISTS llm_connections CASCADE")
    op.execute("DROP TYPE IF EXISTS llmprovider")


def downgrade() -> None:
    llmprovider = postgresql.ENUM(
        "openai",
        "anthropic",
        "azure",
        "gemini",
        "bedrock",
        "vertex",
        "ollama",
        "compatible",
        "litellm",
        name="llmprovider",
        create_type=False,
    )
    llmprovider.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "llm_connections",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=False), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("provider", llmprovider, nullable=False),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column("api_key_enc", sa.Text(), nullable=True),
        sa.Column("base_url", sa.Text(), nullable=True),
        sa.Column("timeout_s", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("max_tokens", sa.Integer(), nullable=False, server_default="4096"),
        sa.Column("config", postgresql.JSONB(), nullable=True),
        sa.Column("is_fallback", sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column("use_for_embedding", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("input_cost_per_1k_tokens", sa.Numeric(10, 4), nullable=True),
        sa.Column("output_cost_per_1k_tokens", sa.Numeric(10, 4), nullable=True),
        sa.Column("cost_currency", sa.String(3), nullable=True, server_default="USD"),
        sa.Column("cost_configured_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cost_configured_by", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
