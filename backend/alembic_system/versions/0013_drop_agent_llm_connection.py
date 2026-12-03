"""Drop the agent pointer at a legacy LLM connection.

The selected model is the agent's model name, resolved through the AI Gateway.

Revision ID: 0013_drop_agent_llm_connection
Revises: 0012_agent_runtime_tasks
Create Date: 2026-12-03
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0013_drop_agent_llm_connection"
down_revision: Union[str, None] = "0012_agent_runtime_tasks"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS ai.agents DROP COLUMN IF EXISTS llm_connection_id")


def downgrade() -> None:
    op.execute("ALTER TABLE IF EXISTS ai.agents ADD COLUMN IF NOT EXISTS llm_connection_id INTEGER")
