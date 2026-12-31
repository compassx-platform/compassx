"""Create AgentX profile, channel, message, task, approval, brief, routine, and memory tables.

Revision ID: 0019_agentx_module
Revises: 0018_voice_traces
Create Date: 2026-12-31
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0019_agentx_module"
down_revision: Union[str, None] = "0018_voice_traces"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS agentx;")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_profiles (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            model_endpoint_id INTEGER,
            brief_time VARCHAR(8) NOT NULL DEFAULT '08:00',
            timezone VARCHAR(64),
            check_in_interval_minutes INTEGER NOT NULL DEFAULT 180,
            paused BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_agentx_profile_user
        ON agentx.agentx_profiles (workspace_id, user_id);
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_channels (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            profile_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_profiles(id) ON DELETE CASCADE,
            kind VARCHAR(16) NOT NULL,
            name VARCHAR(255) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_agentx_main_channel
        ON agentx.agentx_channels (profile_id)
        WHERE kind = 'main';
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_channels_profile ON agentx.agentx_channels (profile_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_messages (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            channel_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_channels(id) ON DELETE CASCADE,
            role VARCHAR(16) NOT NULL,
            content TEXT NOT NULL,
            task_id VARCHAR(32),
            approval_id VARCHAR(32),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_messages_channel ON agentx.agentx_messages (channel_id, created_at);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_tasks (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            profile_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_profiles(id) ON DELETE CASCADE,
            channel_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_channels(id) ON DELETE CASCADE,
            title VARCHAR(255) NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'active',
            steps JSONB NOT NULL DEFAULT '[]'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_tasks_owner ON agentx.agentx_tasks (workspace_id, user_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_approvals (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            task_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_tasks(id) ON DELETE CASCADE,
            action VARCHAR(64) NOT NULL,
            target TEXT NOT NULL DEFAULT '',
            summary TEXT NOT NULL DEFAULT '',
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            resolved_at TIMESTAMPTZ
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_approvals_task ON agentx.agentx_approvals (task_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_briefs (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            profile_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_profiles(id) ON DELETE CASCADE,
            kind VARCHAR(16) NOT NULL,
            status VARCHAR(16) NOT NULL,
            body TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_briefs_profile ON agentx.agentx_briefs (profile_id, created_at);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_routines (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            profile_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_profiles(id) ON DELETE CASCADE,
            title VARCHAR(255) NOT NULL,
            instruction TEXT NOT NULL,
            schedule VARCHAR(128) NOT NULL,
            channel_id VARCHAR(32) REFERENCES agentx.agentx_channels(id) ON DELETE SET NULL,
            enabled BOOLEAN NOT NULL DEFAULT TRUE,
            next_run_at TIMESTAMPTZ,
            last_run_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_routines_profile ON agentx.agentx_routines (profile_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS agentx.agentx_memory (
            id VARCHAR(32) PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            profile_id VARCHAR(32) NOT NULL REFERENCES agentx.agentx_profiles(id) ON DELETE CASCADE,
            note TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agentx_memory_profile ON agentx.agentx_memory (profile_id);"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agentx.agentx_memory;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_routines;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_briefs;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_approvals;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_tasks;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_messages;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_channels;")
    op.execute("DROP TABLE IF EXISTS agentx.agentx_profiles;")
    op.execute("DROP SCHEMA IF EXISTS agentx;")
