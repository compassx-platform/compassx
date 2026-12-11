"""Optional expiry date on catalog secrets.

Revision ID: 0008_secret_expiry
Revises: 0007_catalog_secrets
Create Date: 2026-12-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_secret_expiry"
down_revision: Union[str, None] = "0007_catalog_secrets"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("catalog_v2_secrets", sa.Column("expires_at", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("catalog_v2_secrets", "expires_at")
