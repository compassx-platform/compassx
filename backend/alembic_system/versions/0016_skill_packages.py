"""Store multi-file skill packages and runtime agent bindings.

Revision ID: 0016_skill_packages
Revises: 0015_app_git_secret_ref
Create Date: 2026-12-13
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0016_skill_packages"
down_revision: Union[str, None] = "0015_app_git_secret_ref"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.skill_files (
            id SERIAL PRIMARY KEY,
            skill_id INTEGER NOT NULL REFERENCES ai.skills(id) ON DELETE CASCADE,
            path VARCHAR(512) NOT NULL,
            content TEXT NOT NULL,
            CONSTRAINT uq_skill_file_path UNIQUE (skill_id, path)
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.skill_runtime_bindings (
            id SERIAL PRIMARY KEY,
            skill_id INTEGER NOT NULL REFERENCES ai.skills(id) ON DELETE CASCADE,
            agent_type VARCHAR(64) NOT NULL,
            CONSTRAINT uq_skill_runtime_agent UNIQUE (skill_id, agent_type)
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_skill_runtime_bindings_type ON ai.skill_runtime_bindings (agent_type);"
    )
    op.execute(
        """
        INSERT INTO ai.skill_files (skill_id, path, content)
        SELECT s.id, 'SKILL.md', COALESCE(s.body, '')
        FROM ai.skills s
        WHERE NOT EXISTS (
            SELECT 1 FROM ai.skill_files f
            WHERE f.skill_id = s.id AND f.path = 'SKILL.md'
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai.skill_runtime_bindings;")
    op.execute("DROP TABLE IF EXISTS ai.skill_files;")
