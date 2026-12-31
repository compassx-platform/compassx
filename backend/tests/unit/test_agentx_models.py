from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.models import (
    AgentXApproval,
    AgentXBrief,
    AgentXChannel,
    AgentXMemory,
    AgentXMessage,
    AgentXProfile,
    AgentXRoutine,
    AgentXTask,
)


def test_agentx_tables_create_on_system_base():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            AgentXProfile.__table__,
            AgentXChannel.__table__,
            AgentXMessage.__table__,
            AgentXTask.__table__,
            AgentXApproval.__table__,
            AgentXBrief.__table__,
            AgentXRoutine.__table__,
            AgentXMemory.__table__,
        ],
    )
    tables = set(inspect(engine).get_table_names())
    assert {
        "agentx_profiles",
        "agentx_channels",
        "agentx_messages",
        "agentx_tasks",
        "agentx_approvals",
        "agentx_briefs",
        "agentx_routines",
        "agentx_memory",
    }.issubset(tables)
