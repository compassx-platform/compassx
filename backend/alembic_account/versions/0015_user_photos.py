"""Profile photos for users.

Revision ID: 0015_user_photos
Revises: 0014_migrate_ontology_pages
Create Date: 2026-12-31
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015_user_photos"
down_revision: Union[str, None] = "0014_migrate_ontology_pages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Backend startup runs create_all, so the table may already exist.
    if sa.inspect(op.get_bind()).has_table("um_user_photos"):
        return
    op.create_table(
        "um_user_photos",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("um_users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("data_url", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("um_user_photos")
