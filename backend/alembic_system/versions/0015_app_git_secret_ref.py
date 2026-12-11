"""Store a catalog secret name on an app.

Revision ID: 0015_app_git_secret_ref
Revises: 0014_agent_runtime_app_target
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0015_app_git_secret_ref"
down_revision: Union[str, None] = "0014_agent_runtime_app_target"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE apps.apps ADD COLUMN IF NOT EXISTS git_secret_ref VARCHAR(800);")


def downgrade() -> None:
    op.execute("ALTER TABLE apps.apps DROP COLUMN IF EXISTS git_secret_ref;")
