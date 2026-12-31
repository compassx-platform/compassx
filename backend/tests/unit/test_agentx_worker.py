import ast
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import SystemBase
from app.agentx.models import AgentXBrief, AgentXChannel, AgentXMessage, AgentXProfile
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.signals import collect_signals
from app.agentx.worker import due_profiles, run_due_brief, start_worker, stop_worker, tick

ADMIN = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
SIGNAL_KEYS = (
    "failed_jobs",
    "notebook_runs",
    "dashboard_updates",
    "catalog_updates",
    "agent_sessions",
    "user_notebooks",
    "user_jobs",
    "user_dashboards",
    "user_files",
    "user_documents",
    "user_agent_chats",
)
AGENTX_ROOT = Path(__file__).resolve().parents[2] / "app" / "agentx"
MAIN_PY = Path(__file__).resolve().parents[2] / "app" / "main.py"


def _engine():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[
            AgentXProfile.__table__,
            AgentXChannel.__table__,
            AgentXMessage.__table__,
            AgentXBrief.__table__,
        ],
    )
    return engine


def _db():
    return sessionmaker(bind=_engine())()


def _account_db(user_id="u1", workspace_id="w1", role="workspace_admin", email="ada@example.com"):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    db = sessionmaker(bind=engine)()
    db.execute(text("CREATE TABLE um_users (id TEXT PRIMARY KEY, email TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE principals (id TEXT PRIMARY KEY, email TEXT, is_account_admin INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE workspace_memberships (workspace_id TEXT NOT NULL, principal_id TEXT NOT NULL, role TEXT NOT NULL)"))
    db.execute(text("INSERT INTO um_users (id, email) VALUES (:id, :email)"), {"id": user_id, "email": email})
    db.execute(text("INSERT INTO principals (id, email, is_account_admin) VALUES (:id, :email, 0)"), {"id": user_id, "email": email})
    db.execute(
        text("INSERT INTO workspace_memberships (workspace_id, principal_id, role) VALUES (:workspace_id, :user_id, :role)"),
        {"workspace_id": workspace_id, "user_id": user_id, "role": role},
    )
    db.commit()
    return db


def _profile(**overrides):
    values = {
        "id": "axp_test",
        "paused": False,
        "brief_time": "08:00",
        "timezone": None,
        "check_in_interval_minutes": 180,
        "workspace_id": "w1",
        "user_id": "u1",
        "created_at": datetime(2026, 12, 31, 7, 0, tzinfo=timezone.utc),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _recent_check_in(profile, now):
    return SimpleNamespace(
        profile_id=profile.id,
        kind="check_in",
        status="ready",
        created_at=now - timedelta(minutes=30),
    )


def _ready_morning(profile, now):
    return SimpleNamespace(
        profile_id=profile.id,
        kind="morning",
        status="ready",
        created_at=now.replace(hour=8, minute=0, second=0, microsecond=0),
    )


def test_paused_profile_is_not_due():
    paused = SimpleNamespace(paused=True, brief_time="08:00", timezone=None, check_in_interval_minutes=180)
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    assert due_profiles([paused], now) == []


def test_brief_writes_ready_row(monkeypatch):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SystemBase.metadata.create_all(
        bind=engine,
        tables=[AgentXProfile.__table__, AgentXChannel.__table__, AgentXMessage.__table__, AgentXBrief.__table__],
    )
    db = sessionmaker(bind=engine)()
    user = {"id": "u1", "workspace_id": "w1", "is_account_admin": True, "workspace_role": "workspace_admin"}
    GetProfile(db).execute(user, default_model_endpoint_id=1)
    monkeypatch.setattr("app.agentx.signals.collect_signals", lambda db, user: {"failed_jobs": ["daily-sales"]})
    brief = run_due_brief(db, user, kind="morning")
    assert brief.status == "ready"
    assert "daily-sales" in brief.body


def test_collect_signals_returns_expected_keys_when_tables_missing(monkeypatch):
    db = _db()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert set(SIGNAL_KEYS).issubset(signals)
    for key in SIGNAL_KEYS:
        assert signals[key] == []


def test_morning_brief_due_when_local_time_matches_and_none_today():
    profile = _profile()
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    due = due_profiles([profile], now, briefs=[_recent_check_in(profile, now)])
    assert due == [profile]


def test_morning_brief_not_due_when_already_written_for_local_date():
    profile = _profile()
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    briefs = [
        SimpleNamespace(
            profile_id=profile.id,
            kind="morning",
            status="ready",
            created_at=datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc),
        ),
        _recent_check_in(profile, now),
    ]
    assert due_profiles([profile], now, briefs=briefs) == []


def test_empty_timezone_uses_utc():
    profile = _profile(timezone="")
    utc_morning = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    kolkata_morning = datetime(2026, 12, 31, 2, 30, tzinfo=timezone.utc)
    assert due_profiles([profile], utc_morning, briefs=[_recent_check_in(profile, utc_morning)]) == [profile]
    assert due_profiles([profile], kolkata_morning, briefs=[_recent_check_in(profile, kolkata_morning)]) == []


def test_timezone_shifts_morning_brief():
    profile = _profile(timezone="Asia/Kolkata")
    now = datetime(2026, 12, 31, 2, 30, tzinfo=timezone.utc)
    assert due_profiles([profile], now, briefs=[_recent_check_in(profile, now)]) == [profile]
    before_local_brief = datetime(2026, 12, 31, 2, 0, tzinfo=timezone.utc)
    assert due_profiles([profile], before_local_brief, briefs=[_recent_check_in(profile, before_local_brief)]) == []
    utc_eight = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    assert due_profiles([profile], utc_eight, briefs=[_recent_check_in(profile, utc_eight)]) == [profile]


def test_morning_brief_still_due_at_0801():
    profile = _profile()
    now = datetime(2026, 12, 31, 8, 1, tzinfo=timezone.utc)
    assert due_profiles([profile], now, briefs=[_recent_check_in(profile, now)]) == [profile]


def test_failed_morning_brief_retries_on_next_interval():
    profile = _profile()
    failed = SimpleNamespace(
        profile_id=profile.id,
        kind="morning",
        status="failed",
        created_at=datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc),
    )
    soon = datetime(2026, 12, 31, 8, 15, tzinfo=timezone.utc)
    later = datetime(2026, 12, 31, 11, 0, tzinfo=timezone.utc)
    assert due_profiles([profile], soon, briefs=[failed, _recent_check_in(profile, soon)]) == []
    assert due_profiles([profile], later, briefs=[failed, _recent_check_in(profile, later)]) == [profile]


def test_failed_check_in_not_due_after_one_minute():
    profile = _profile(brief_time="09:00")
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    briefs = [
        _ready_morning(profile, now),
        SimpleNamespace(
            profile_id=profile.id,
            kind="check_in",
            status="failed",
            created_at=now - timedelta(minutes=1),
        ),
    ]
    assert due_profiles([profile], now, briefs=briefs) == []


def test_user_document_isolation(monkeypatch):
    engine = _engine()
    db = sessionmaker(bind=engine)()
    db.execute(
        text(
            """
            CREATE TABLE documents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL
            )
            """
        )
    )
    db.execute(
        text(
            "INSERT INTO documents (id, name, user_id, workspace_id) VALUES "
            "('d1', 'mine', 'u1', 'w1'), ('d2', 'theirs', 'u2', 'w1'), ('d3', 'other-ws', 'u1', 'w2')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["user_documents"] == ["mine"]


def _signal_db():
    engine = _engine()
    return sessionmaker(bind=engine)()


def test_user_dashboards_do_not_leak_other_workspaces(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE dashboards (id TEXT PRIMARY KEY, name TEXT, created_by TEXT, updated_at TEXT)"))
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(
        text(
            """
            CREATE TABLE catalog_dashboards (
                id TEXT PRIMARY KEY,
                schema_id TEXT NOT NULL,
                name TEXT NOT NULL,
                dashboard_id TEXT,
                owner TEXT,
                created_by TEXT,
                updated_at TEXT
            )
            """
        )
    )
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('c1', 0), ('c2', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('s1', 'c1'), ('s2', 'c2')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('b1', 'c1', 'w1'), ('b2', 'c2', 'w2')"))
    db.execute(text("INSERT INTO dashboards (id, name, created_by, updated_at) VALUES ('d1', 'ws1-dash', 'u1', '2026-12-31'), ('d2', 'ws2-dash', 'u1', '2026-12-31')"))
    db.execute(
        text(
            "INSERT INTO catalog_dashboards (id, schema_id, name, dashboard_id, owner, created_by, updated_at) VALUES "
            "('cd1', 's1', 'ws1-dash', 'd1', 'u1', 'u1', '2026-12-31'), "
            "('cd2', 's2', 'ws2-dash', 'd2', 'u1', 'u1', '2026-12-31')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["user_dashboards"] == ["ws1-dash"]
    assert "ws2-dash" not in signals["dashboard_updates"]
    assert "ws1-dash" in signals["dashboard_updates"]


def test_user_volume_files_are_workspace_scoped(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_volumes (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL)"))
    db.execute(
        text(
            "CREATE TABLE catalog_v2_volume_files (id TEXT PRIMARY KEY, volume_id TEXT NOT NULL, file_name TEXT NOT NULL, uploaded_by TEXT NOT NULL)"
        )
    )
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('c1', 0), ('c2', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('s1', 'c1'), ('s2', 'c2')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('b1', 'c1', 'w1'), ('b2', 'c2', 'w2')"))
    db.execute(text("INSERT INTO catalog_v2_volumes (id, schema_id) VALUES ('v1', 's1'), ('v2', 's2')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_volume_files (id, volume_id, file_name, uploaded_by) VALUES "
            "('f1', 'v1', 'mine.csv', 'u1'), ('f2', 'v2', 'other-ws.csv', 'u1')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["user_files"] == ["mine.csv"]


def test_notebook_runs_exclude_query_tasks(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE jobs (job_id TEXT PRIMARY KEY, workspace_id TEXT, name TEXT)"))
    db.execute(text("CREATE TABLE job_runs (job_run_id TEXT PRIMARY KEY, job_id TEXT, job_version INTEGER)"))
    db.execute(text("CREATE TABLE job_versions (job_id TEXT, version_number INTEGER, task_definitions TEXT)"))
    db.execute(
        text(
            "CREATE TABLE task_runs (task_run_id TEXT PRIMARY KEY, job_run_id TEXT, task_key TEXT, execution_ref TEXT, started_at TEXT, ended_at TEXT)"
        )
    )
    db.execute(text("INSERT INTO jobs (job_id, workspace_id, name) VALUES ('j1', 'w1', 'daily')"))
    db.execute(text("INSERT INTO job_runs (job_run_id, job_id, job_version) VALUES ('r1', 'j1', 1)"))
    db.execute(
        text(
            """
            INSERT INTO job_versions (job_id, version_number, task_definitions) VALUES (
                'j1', 1,
                '[{"task_key":"run-nb","task_type":"notebook"},{"task_key":"run-sql","task_type":"query"}]'
            )
            """
        )
    )
    db.execute(
        text(
            "INSERT INTO task_runs (task_run_id, job_run_id, task_key, execution_ref, started_at, ended_at) VALUES "
            "('t1', 'r1', 'run-nb', 'nb-1', '2026-12-31', '2026-12-31'), "
            "('t2', 'r1', 'run-sql', 'sql-1', '2026-12-31', '2026-12-31')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["notebook_runs"] == ["run-nb"]
    assert "run-sql" not in signals["notebook_runs"]


def test_user_agent_chats_empty_without_user_column(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT, created_by TEXT, workspace_id TEXT)"))
    db.execute(text("CREATE TABLE chat_sessions (id INTEGER PRIMARY KEY, agent_id INTEGER, title TEXT, workspace_id TEXT, updated_at TEXT)"))
    db.execute(text("INSERT INTO agents (id, name, created_by, workspace_id) VALUES (1, 'helper', 'u1', 'w1')"))
    db.execute(text("INSERT INTO chat_sessions (id, agent_id, title, workspace_id, updated_at) VALUES (1, 1, 'someone-elses-chat', 'w1', '2026-12-31')"))
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["user_agent_chats"] == []


def test_shared_catalog_rows_are_not_duplicated(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_tables (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL, name TEXT NOT NULL, updated_at TEXT)"))
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('shared', 1)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('ss', 'shared')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES "
            "('b1', 'shared', 'w1'), ('b2', 'shared', 'w2')"
        )
    )
    db.execute(text("INSERT INTO catalog_v2_tables (id, schema_id, name, updated_at) VALUES ('t1', 'ss', 'shared-table', '2026-12-31')"))
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["catalog_updates"].count("shared-table") == 1


def test_user_files_match_uploaded_by_id_or_email(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_volumes (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL, owner TEXT)"))
    db.execute(
        text(
            "CREATE TABLE catalog_v2_volume_files (id TEXT PRIMARY KEY, volume_id TEXT NOT NULL, file_name TEXT NOT NULL, uploaded_by TEXT)"
        )
    )
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('c1', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('s1', 'c1')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('b1', 'c1', 'w1')"))
    db.execute(text("INSERT INTO catalog_v2_volumes (id, schema_id, owner) VALUES ('v1', 's1', 'u1'), ('v2', 's1', 'u2')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_volume_files (id, volume_id, file_name, uploaded_by) VALUES "
            "('f1', 'v1', 'by-id.csv', 'u1'), "
            "('f2', 'v1', 'by-email.csv', 'ada@example.com'), "
            "('f3', 'v1', 'empty-mine.csv', ''), "
            "('f4', 'v2', 'empty-other.csv', ''), "
            "('f5', 'v1', 'someone-else.csv', 'u2')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    user = {**ADMIN, "email": "ada@example.com"}
    signals = collect_signals(db, user)
    assert "by-id.csv" in signals["user_files"]
    assert "by-email.csv" in signals["user_files"]
    assert "empty-mine.csv" not in signals["user_files"]
    assert "empty-other.csv" not in signals["user_files"]
    assert "someone-else.csv" not in signals["user_files"]


def test_user_files_match_principal_id_when_session_email_is_empty(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_volumes (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL, owner TEXT)"))
    db.execute(
        text(
            "CREATE TABLE catalog_v2_volume_files (id TEXT PRIMARY KEY, volume_id TEXT NOT NULL, file_name TEXT NOT NULL, uploaded_by TEXT)"
        )
    )
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('c1', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('s1', 'c1')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('b1', 'c1', 'w1')"))
    db.execute(text("INSERT INTO catalog_v2_volumes (id, schema_id, owner) VALUES ('v1', 's1', 'u1')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_volume_files (id, volume_id, file_name, uploaded_by) VALUES "
            "('f1', 'v1', 'ui-upload.csv', 'u1')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    user = {**ADMIN, "email": ""}
    signals = collect_signals(db, user)
    assert "ui-upload.csv" in signals["user_files"]


def test_user_agent_chats_use_ask_conversation_owner(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE chat_sessions (id INTEGER PRIMARY KEY, agent_id INTEGER, title TEXT, workspace_id TEXT, updated_at TEXT)"))
    db.execute(text("CREATE TABLE ask_conversations (id INTEGER PRIMARY KEY, workspace_id TEXT, user_id TEXT, title TEXT, updated_at TEXT)"))
    db.execute(text("CREATE TABLE ask_agent_sessions (id INTEGER PRIMARY KEY, conversation_id INTEGER, agent_id INTEGER, chat_session_id INTEGER)"))
    db.execute(text("INSERT INTO chat_sessions (id, agent_id, title, workspace_id, updated_at) VALUES (1, 1, 'my-ask-chat', 'w1', '2026-12-31'), (2, 1, 'other-chat', 'w1', '2026-12-31')"))
    db.execute(text("INSERT INTO ask_conversations (id, workspace_id, user_id, title, updated_at) VALUES (10, 'w1', 'u1', 'mine', '2026-12-31'), (11, 'w1', 'u2', 'theirs', '2026-12-31')"))
    db.execute(text("INSERT INTO ask_agent_sessions (id, conversation_id, agent_id, chat_session_id) VALUES (1, 10, 1, 1), (2, 11, 1, 2)"))
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert signals["user_agent_chats"] == ["my-ask-chat"]


def test_user_agent_chats_union_ask_and_private_agent(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE agents (id INTEGER PRIMARY KEY, name TEXT, created_by TEXT, workspace_id TEXT, visibility TEXT)"))
    db.execute(text("CREATE TABLE chat_sessions (id INTEGER PRIMARY KEY, agent_id INTEGER, title TEXT, workspace_id TEXT, updated_at TEXT)"))
    db.execute(text("CREATE TABLE ask_conversations (id INTEGER PRIMARY KEY, workspace_id TEXT, user_id TEXT, title TEXT, updated_at TEXT)"))
    db.execute(text("CREATE TABLE ask_agent_sessions (id INTEGER PRIMARY KEY, conversation_id INTEGER, agent_id INTEGER, chat_session_id INTEGER)"))
    db.execute(
        text(
            "INSERT INTO agents (id, name, created_by, workspace_id, visibility) VALUES "
            "(1, 'shared', 'u1', 'w1', 'shared'), "
            "(2, 'private', 'u1', 'w1', 'private')"
        )
    )
    db.execute(
        text(
            "INSERT INTO chat_sessions (id, agent_id, title, workspace_id, updated_at) VALUES "
            "(1, 1, 'my-ask-chat', 'w1', '2026-12-31 10:00:00'), "
            "(2, 2, 'my-private-chat', 'w1', '2026-12-31 11:00:00'), "
            "(3, 1, 'shared-chat', 'w1', '2026-12-31 12:00:00')"
        )
    )
    db.execute(text("INSERT INTO ask_conversations (id, workspace_id, user_id, title, updated_at) VALUES (10, 'w1', 'u1', 'mine', '2026-12-31')"))
    db.execute(text("INSERT INTO ask_agent_sessions (id, conversation_id, agent_id, chat_session_id) VALUES (1, 10, 1, 1)"))
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert "my-ask-chat" in signals["user_agent_chats"]
    assert "my-private-chat" in signals["user_agent_chats"]
    assert "shared-chat" not in signals["user_agent_chats"]


def test_empty_uploaded_by_files_are_excluded(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_volumes (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL, owner TEXT, created_by TEXT)"))
    db.execute(
        text(
            "CREATE TABLE catalog_v2_volume_files (id TEXT PRIMARY KEY, volume_id TEXT NOT NULL, file_name TEXT NOT NULL, uploaded_by TEXT)"
        )
    )
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('c1', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('s1', 'c1')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('b1', 'c1', 'w1')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_volumes (id, schema_id, owner, created_by) VALUES "
            "('v1', 's1', 'u1', 'u1'), ('v2', 's1', 'u2', 'u2')"
        )
    )
    db.execute(
        text(
            "INSERT INTO catalog_v2_volume_files (id, volume_id, file_name, uploaded_by) VALUES "
            "('f1', 'v1', 'created-by-me.csv', ''), "
            "('f2', 'v2', 'not-mine.csv', ''), "
            "('f3', 'v1', 'null-owner.csv', NULL), "
            "('f4', 'v1', 'mine.csv', 'u1')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert "mine.csv" in signals["user_files"]
    assert "created-by-me.csv" not in signals["user_files"]
    assert "not-mine.csv" not in signals["user_files"]
    assert "null-owner.csv" not in signals["user_files"]


def test_tick_loads_user_email_from_account_db(monkeypatch):
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    profile.created_at = now
    db.commit()
    account_db = _account_db()
    captured = {}

    def fake_collect(db, user):
        captured.update(user)
        return {"failed_jobs": []}

    monkeypatch.setattr("app.agentx.signals.collect_signals", fake_collect)
    monkeypatch.setattr("app.agentx.worker._account_session", lambda: account_db)
    tick(db, now=now)
    assert captured.get("email") == "ada@example.com"


def test_all_workspaces_catalog_assets_are_included(monkeypatch):
    db = _signal_db()
    db.execute(text("CREATE TABLE catalog_v2_catalogs (id TEXT PRIMARY KEY, all_workspaces INTEGER NOT NULL DEFAULT 0)"))
    db.execute(text("CREATE TABLE catalog_v2_schemas (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_workspace_bindings (id TEXT PRIMARY KEY, catalog_id TEXT NOT NULL, workspace_id TEXT NOT NULL)"))
    db.execute(text("CREATE TABLE catalog_v2_tables (id TEXT PRIMARY KEY, schema_id TEXT NOT NULL, name TEXT NOT NULL, updated_at TEXT)"))
    db.execute(text("INSERT INTO catalog_v2_catalogs (id, all_workspaces) VALUES ('shared', 1), ('private', 0)"))
    db.execute(text("INSERT INTO catalog_v2_schemas (id, catalog_id) VALUES ('ss', 'shared'), ('sp', 'private')"))
    db.execute(text("INSERT INTO catalog_v2_workspace_bindings (id, catalog_id, workspace_id) VALUES ('bp', 'private', 'w2')"))
    db.execute(
        text(
            "INSERT INTO catalog_v2_tables (id, schema_id, name, updated_at) VALUES "
            "('t1', 'ss', 'shared-table', '2026-12-31'), ('t2', 'sp', 'other-table', '2026-12-31')"
        )
    )
    db.commit()
    monkeypatch.setattr("app.agentx.signals._account_session", lambda db: None)
    signals = collect_signals(db, ADMIN)
    assert "shared-table" in signals["catalog_updates"]
    assert "other-table" not in signals["catalog_updates"]


def test_check_in_due_after_interval():
    profile = _profile(brief_time="09:00")
    now = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)
    recent = [
        _ready_morning(profile, now),
        SimpleNamespace(
            profile_id=profile.id,
            kind="check_in",
            created_at=now - timedelta(minutes=30),
        ),
    ]
    stale = [
        _ready_morning(profile, now),
        SimpleNamespace(
            profile_id=profile.id,
            kind="check_in",
            created_at=now - timedelta(minutes=180),
        ),
    ]
    assert due_profiles([profile], now, briefs=recent) == []
    assert due_profiles([profile], now, briefs=stale) == [profile]
    aged = _profile(brief_time="23:00", created_at=now - timedelta(minutes=180))
    assert due_profiles([aged], now) == [aged]


def test_run_due_brief_posts_system_message(monkeypatch):
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    channel = db.query(AgentXChannel).filter_by(profile_id=profile.id, kind="main").one()
    monkeypatch.setattr("app.agentx.signals.collect_signals", lambda db, user: {"failed_jobs": ["daily-sales"]})
    brief = run_due_brief(db, ADMIN, kind="morning")
    message = db.query(AgentXMessage).filter_by(channel_id=channel.id, role="system").one()
    assert brief.body in message.content or "daily-sales" in message.content
    stored = db.query(AgentXBrief).filter_by(id=brief.id).one()
    assert stored.kind == "morning"
    assert stored.user_id == "u1"
    assert stored.workspace_id == "w1"


def test_run_due_brief_writes_failed_status_on_exception(monkeypatch):
    db = _db()
    GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)

    def boom(db, user):
        raise RuntimeError("signals unavailable")

    monkeypatch.setattr("app.agentx.signals.collect_signals", boom)
    brief = run_due_brief(db, ADMIN, kind="check_in")
    assert brief.status == "failed"
    stored = db.query(AgentXBrief).one()
    assert stored.status == "failed"
    assert stored.kind == "check_in"


def test_pause_stops_briefs(monkeypatch):
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    profile.paused = True
    db.commit()
    monkeypatch.setattr("app.agentx.signals.collect_signals", lambda db, user: {"failed_jobs": ["daily-sales"]})
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    tick(db, now=now, account_db=_account_db())
    assert db.query(AgentXBrief).count() == 0
    assert db.query(AgentXMessage).filter_by(role="system").count() == 0


def test_tick_writes_morning_brief_when_due(monkeypatch):
    db = _db()
    profile = GetProfile(db).execute(ADMIN, default_model_endpoint_id=1)
    now = datetime(2026, 12, 31, 8, 0, tzinfo=timezone.utc)
    profile.created_at = now
    db.commit()
    monkeypatch.setattr("app.agentx.signals.collect_signals", lambda db, user: {"failed_jobs": ["daily-sales"]})
    tick(db, now=now, account_db=_account_db())
    brief = db.query(AgentXBrief).filter_by(kind="morning").one()
    assert brief.status == "ready"
    assert "daily-sales" in brief.body


def test_tick_and_worker_modules_do_not_import_sandbox():
    forbidden = ("sandbox_service", "DockerSandboxDriver", "KubernetesSandboxDriver", "app.sandbox")
    for path in (AGENTX_ROOT / "worker.py", AGENTX_ROOT / "signals.py"):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        joined = " ".join(imported) + "\n" + text
        for name in forbidden:
            assert name not in joined


def test_start_worker_schedules_tick_every_60_seconds():
    source = (AGENTX_ROOT / "worker.py").read_text(encoding="utf-8")
    assert "60" in source
    main_source = MAIN_PY.read_text(encoding="utf-8")
    assert "start_worker" in main_source
    assert "stop_worker" in main_source

    app = SimpleNamespace(state=SimpleNamespace())

    async def _run():
        start_worker(app)
        task = getattr(app.state, "agentx_worker", None)
        assert task is not None
        await stop_worker(app)
        assert task.cancelled() or task.done()

    asyncio.run(_run())
