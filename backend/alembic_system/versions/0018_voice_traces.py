"""Store voice turns and the trace steps for each one.

Revision ID: 0018_voice_traces
Revises: 0017_ask_conversations
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0018_voice_traces"
down_revision: Union[str, None] = "0017_ask_conversations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.voice_turns (
            id SERIAL PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            utterance TEXT NOT NULL,
            route VARCHAR(300) NOT NULL DEFAULT '',
            asset TEXT NOT NULL DEFAULT '',
            model VARCHAR(200) NOT NULL DEFAULT '',
            model_host VARCHAR(255) NOT NULL DEFAULT '',
            model_status VARCHAR(32) NOT NULL DEFAULT 'skipped',
            outcome VARCHAR(32) NOT NULL DEFAULT 'started',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_voice_turns_owner
        ON ai.voice_turns (workspace_id, user_id, created_at DESC);
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.voice_trace_steps (
            id SERIAL PRIMARY KEY,
            turn_id INTEGER NOT NULL REFERENCES ai.voice_turns(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            step VARCHAR(32) NOT NULL,
            status VARCHAR(32) NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            model VARCHAR(200) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_voice_trace_steps_turn ON ai.voice_trace_steps (turn_id, seq);"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai.voice_trace_steps;")
    op.execute("DROP TABLE IF EXISTS ai.voice_turns;")
