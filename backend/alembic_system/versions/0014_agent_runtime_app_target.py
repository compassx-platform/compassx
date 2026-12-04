"""Record which configured app an agent runtime session is working on.

Revision ID: 0014_agent_runtime_app_target
Revises: 0013_drop_agent_llm_connection
Create Date: 2026-12-04
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014_agent_runtime_app_target"
down_revision: Union[str, None] = "0013_drop_agent_llm_connection"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "agent_runtime_sessions" not in insp.get_table_names():
        return
    columns = {column["name"] for column in insp.get_columns("agent_runtime_sessions")}
    if "app_id" not in columns:
        op.add_column("agent_runtime_sessions", sa.Column("app_id", sa.String(length=64), nullable=True))
    if "intent" not in columns:
        op.add_column("agent_runtime_sessions", sa.Column("intent", sa.String(length=32), nullable=True))
    if "preview_url" not in columns:
        op.add_column("agent_runtime_sessions", sa.Column("preview_url", sa.String(length=512), nullable=True))


def downgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    if "agent_runtime_sessions" not in insp.get_table_names():
        return
    columns = {column["name"] for column in insp.get_columns("agent_runtime_sessions")}
    if "preview_url" in columns:
        op.drop_column("agent_runtime_sessions", "preview_url")
    if "intent" in columns:
        op.drop_column("agent_runtime_sessions", "intent")
    if "app_id" in columns:
        op.drop_column("agent_runtime_sessions", "app_id")
