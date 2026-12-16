"""Store Ask conversations, messages, and the agent session each one continues.

Revision ID: 0017_ask_conversations
Revises: 0016_skill_packages
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0017_ask_conversations"
down_revision: Union[str, None] = "0016_skill_packages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.ask_conversations (
            id SERIAL PRIMARY KEY,
            workspace_id VARCHAR(36) NOT NULL,
            user_id VARCHAR(255) NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_ask_conversations_owner ON ai.ask_conversations (workspace_id, user_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.ask_messages (
            id SERIAL PRIMARY KEY,
            conversation_id INTEGER NOT NULL REFERENCES ai.ask_conversations(id) ON DELETE CASCADE,
            role VARCHAR(16) NOT NULL,
            content TEXT,
            kind VARCHAR(16),
            agent_id VARCHAR(32),
            agent_name TEXT,
            child_session_id INTEGER,
            sql TEXT,
            result JSONB,
            trace JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_ask_messages_conversation ON ai.ask_messages (conversation_id);"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ai.ask_agent_sessions (
            id SERIAL PRIMARY KEY,
            conversation_id INTEGER NOT NULL REFERENCES ai.ask_conversations(id) ON DELETE CASCADE,
            agent_id INTEGER NOT NULL REFERENCES ai.agents(id) ON DELETE CASCADE,
            chat_session_id INTEGER NOT NULL REFERENCES ai.chat_sessions(id) ON DELETE CASCADE,
            CONSTRAINT uq_ask_agent_session UNIQUE (conversation_id, agent_id)
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS ai.ask_agent_sessions;")
    op.execute("DROP TABLE IF EXISTS ai.ask_messages;")
    op.execute("DROP TABLE IF EXISTS ai.ask_conversations;")
