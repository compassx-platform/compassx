"""Widen catalog table_type so managed_postgres fits.

The column was created as varchar(15), the length of postgres_native.
managed_postgres is 16 characters.

Revision ID: 0009_managed_postgres_table_type
Revises: 0008_secret_expiry
Create Date: 2026-12-13
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_managed_postgres_table_type"
down_revision: Union[str, None] = "0008_secret_expiry"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "catalog_v2_tables",
        "table_type",
        existing_type=sa.String(length=15),
        type_=sa.String(length=32),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "catalog_v2_tables",
        "table_type",
        existing_type=sa.String(length=32),
        type_=sa.String(length=15),
        existing_nullable=False,
    )
