"""Collect workspace and per-user activity for AgentX briefs and check-ins."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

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

_LIMIT = 20
_OWNER_COLUMNS = ("user_id", "owner_user_id", "owner", "created_by", "uploaded_by")
_NAME_COLUMNS = ("name", "title", "filename", "file_name", "task_key", "path", "file_path")


def collect_signals(db: Session, user: dict) -> dict[str, list[Any]]:
    result = {key: [] for key in SIGNAL_KEYS}
    workspace_id = str(user.get("workspace_id") or "")
    user_id = str(user.get("id") or "")
    identities = _identities(user)
    sessions = _sessions(db)
    try:
        result["failed_jobs"] = _failed_jobs(sessions, workspace_id)
        result["notebook_runs"] = _notebook_runs(sessions, workspace_id)
        result["dashboard_updates"] = _dashboard_updates(sessions, workspace_id)
        result["catalog_updates"] = _catalog_updates(sessions, workspace_id)
        result["agent_sessions"] = _agent_sessions(sessions, workspace_id)
        result["user_notebooks"] = _user_notebooks(sessions, workspace_id, user_id)
        result["user_jobs"] = _user_jobs(sessions, workspace_id, user_id)
        result["user_dashboards"] = _user_dashboards(sessions, workspace_id, user_id)
        result["user_files"] = _user_files(sessions, workspace_id, identities)
        result["user_documents"] = _user_documents(sessions, workspace_id, user_id)
        result["user_agent_chats"] = _user_agent_chats(sessions, workspace_id, identities)
    finally:
        for session, owned in sessions:
            if owned:
                session.close()
    return result


def _sessions(db: Session) -> list[tuple[Session, bool]]:
    sessions: list[tuple[Session, bool]] = [(db, False)]
    account = _account_session(db)
    if account is not None:
        sessions.append((account, True))
    return sessions


def _account_session(db: Session) -> Session | None:
    try:
        from app.database import AccountSessionLocal
    except Exception:
        return None
    if AccountSessionLocal is None:
        return None
    try:
        account = AccountSessionLocal()
    except Exception:
        return None
    if account is db:
        return None
    try:
        if account.get_bind() is db.get_bind():
            account.close()
            return None
    except Exception:
        pass
    return account


def _failed_jobs(sessions, workspace_id: str) -> list[str]:
    sql = """
        SELECT jobs.name
        FROM {runs} AS runs
        JOIN {jobs} AS jobs ON jobs.job_id = runs.job_id
        WHERE LOWER(CAST(runs.state AS TEXT)) = 'failed'
          AND CAST(jobs.workspace_id AS TEXT) = :workspace_id
        ORDER BY COALESCE(runs.ended_at, runs.started_at) DESC
        LIMIT :limit
    """
    return _query_joined(
        sessions,
        left=("job_runs", ("jobs", None)),
        right=("jobs", ("jobs", None)),
        sql=sql,
        params={"workspace_id": workspace_id, "limit": _LIMIT},
    )


def _notebook_runs(sessions, workspace_id: str) -> list[str]:
    notebook_runs = _first_table(sessions, ("notebook_runs", (None, "notebooks")))
    if notebook_runs is not None:
        return _workspace_table_rows(notebook_runs, workspace_id, _NAME_COLUMNS)

    task_runs = _first_table(sessions, ("task_runs", ("jobs", None)))
    jobs = _first_table(sessions, ("jobs", ("jobs", None)))
    job_runs = _first_table(sessions, ("job_runs", ("jobs", None)))
    if task_runs is not None and jobs is not None and job_runs is not None and task_runs[0] is jobs[0]:
        session = task_runs[0]
        columns = _columns(session, task_runs[2], task_runs[3])
        name_col = _pick(columns, ("task_key", "execution_ref", "name"))
        if name_col is None:
            return []
        versions = _first_table(sessions, ("job_versions", ("jobs", None)))
        version_join = ""
        version_select = "NULL AS task_definitions"
        if versions is not None and versions[0] is session:
            version_join = (
                f"LEFT JOIN {versions[1]} AS job_versions "
                "ON job_versions.job_id = jobs.job_id AND job_versions.version_number = job_runs.job_version"
            )
            version_select = "job_versions.task_definitions AS task_definitions"
        type_select = "task_runs.task_type AS task_type" if "task_type" in columns else "NULL AS task_type"
        order_col = "COALESCE(task_runs.ended_at, task_runs.started_at)" if "started_at" in columns else "task_runs.task_key"
        rows = _execute_rows(
            session,
            f"""
            SELECT task_runs.{name_col} AS name, task_runs.task_key AS task_key, {type_select}, {version_select}
            FROM {task_runs[1]} AS task_runs
            JOIN {job_runs[1]} AS job_runs ON job_runs.job_run_id = task_runs.job_run_id
            JOIN {jobs[1]} AS jobs ON jobs.job_id = job_runs.job_id
            {version_join}
            WHERE CAST(jobs.workspace_id AS TEXT) = :workspace_id
            ORDER BY {order_col} DESC
            LIMIT :limit
            """,
            {"workspace_id": workspace_id, "limit": _LIMIT * 5},
        )
        names = []
        for row in rows:
            if not _is_notebook_task(row.get("task_key"), row.get("task_type"), row.get("task_definitions")):
                continue
            label = row.get("name") or row.get("task_key")
            if label:
                names.append(str(label))
            if len(names) >= _LIMIT:
                break
        return names

    return _catalog_rows(sessions, "catalog_notebooks", workspace_id, user_id=None)


def _dashboard_updates(sessions, workspace_id: str) -> list[str]:
    dashboards = _first_table(sessions, ("dashboards", (None,)))
    if dashboards is not None and "workspace_id" in _columns(dashboards[0], dashboards[2], dashboards[3]):
        return _workspace_table_rows(dashboards, workspace_id, ("name", "title"))
    operational = _operational_dashboards(sessions, workspace_id, user_id=None)
    if operational:
        return operational
    return _catalog_rows(sessions, "catalog_dashboards", workspace_id, user_id=None)


def _catalog_updates(sessions, workspace_id: str) -> list[str]:
    return _catalog_rows(sessions, "catalog_v2_tables", workspace_id, user_id=None)


def _agent_sessions(sessions, workspace_id: str) -> list[str]:
    found = _first_table(sessions, ("agent_runtime_sessions", (None,)))
    if found is None:
        return []
    return _workspace_table_rows(found, workspace_id, ("title", "name", "id"))


def _user_notebooks(sessions, workspace_id: str, user_id: str) -> list[str]:
    return _catalog_rows(sessions, "catalog_notebooks", workspace_id, user_id=user_id)


def _user_jobs(sessions, workspace_id: str, user_id: str) -> list[str]:
    found = _first_table(sessions, ("jobs", ("jobs", None)))
    if found is None:
        return []
    session, qualified, table, schema = found
    columns = _columns(session, table, schema)
    owner = _pick(columns, ("owner_user_id", "created_by", "user_id", "owner"))
    if owner is None or "workspace_id" not in columns or "name" not in columns:
        return []
    return _execute(
        session,
        f"""
        SELECT name FROM {qualified}
        WHERE {owner} = :user_id
          AND CAST(workspace_id AS TEXT) = :workspace_id
        ORDER BY updated_at DESC
        LIMIT :limit
        """,
        {"user_id": user_id, "workspace_id": workspace_id, "limit": _LIMIT},
    )


def _user_dashboards(sessions, workspace_id: str, user_id: str) -> list[str]:
    dashboards = _first_table(sessions, ("dashboards", (None,)))
    if dashboards is not None and "workspace_id" in _columns(dashboards[0], dashboards[2], dashboards[3]):
        return _owned_table_rows(dashboards, workspace_id, user_id, ("name", "title"))
    operational = _operational_dashboards(sessions, workspace_id, user_id=user_id)
    if operational:
        return operational
    return _catalog_rows(sessions, "catalog_dashboards", workspace_id, user_id=user_id)


def _user_files(sessions, workspace_id: str, identities: list[str]) -> list[str]:
    for spec in (("files", (None, "files")), ("workspace_files", (None, "files"))):
        found = _first_table(sessions, spec)
        if found is None:
            continue
        columns = _columns(found[0], found[2], found[3])
        if "workspace_id" not in columns:
            continue
        rows = _owned_table_rows(found, workspace_id, identities, _NAME_COLUMNS)
        if rows or _pick(columns, _OWNER_COLUMNS):
            return rows
    return _volume_files(sessions, workspace_id, identities)


def _user_documents(sessions, workspace_id: str, user_id: str) -> list[str]:
    owned = _user_owned_rows(
        sessions,
        workspace_id,
        user_id,
        (
            ("documents", (None, "documents")),
            ("rag_documents", ("ai", None)),
        ),
    )
    if owned:
        return owned
    return _rag_documents_for_user(sessions, workspace_id, user_id)


def _user_owned_rows(sessions, workspace_id: str, user_id: str, table_specs) -> list[str]:
    for spec in table_specs:
        found = _first_table(sessions, spec)
        if found is None:
            continue
        rows = _owned_table_rows(found, workspace_id, user_id, _NAME_COLUMNS)
        if rows:
            return rows
        columns = _columns(found[0], found[2], found[3])
        if _pick(columns, _OWNER_COLUMNS):
            return []
    return []


def _user_agent_chats(sessions, workspace_id: str, identities: list[str]) -> list[str]:
    chats = _first_table(sessions, ("chat_sessions", ("ai", None)))
    if chats is None:
        return _ask_conversation_titles(sessions, workspace_id, identities)
    session, chat_table, chat_name, chat_schema = chats
    chat_columns = _columns(session, chat_name, chat_schema)
    chat_owner = _pick(chat_columns, _OWNER_COLUMNS)
    name_col = _pick(chat_columns, ("title", "name")) or "id"
    params: dict[str, Any] = {"limit": _LIMIT, **_identity_params(identities)}
    workspace_filter = ""
    if "workspace_id" in chat_columns:
        workspace_filter = "AND CAST(chats.workspace_id AS TEXT) = :workspace_id"
        params["workspace_id"] = workspace_id
    if chat_owner:
        return _execute(
            session,
            f"""
            SELECT chats.{name_col} FROM {chat_table} AS chats
            WHERE {_identity_match_sql(f"chats.{chat_owner}", identities)}
              {workspace_filter}
            ORDER BY chats.updated_at DESC
            LIMIT :limit
            """,
            params,
        )
    attributed = _ask_linked_chats(sessions, session, chat_table, name_col, workspace_id, identities)
    private = _private_agent_chats(sessions, session, chat_table, name_col, workspace_filter, params, identities)
    unioned = _unique(attributed + private)
    if unioned:
        return unioned[:_LIMIT]
    return _ask_conversation_titles(sessions, workspace_id, identities)


def _rag_documents_for_user(sessions, workspace_id: str, user_id: str) -> list[str]:
    documents = _first_table(sessions, ("rag_documents", ("ai", None)))
    agents = _first_table(sessions, ("agents", ("ai", None)))
    if documents is None or agents is None or documents[0] is not agents[0]:
        return []
    session = documents[0]
    doc_columns = _columns(session, documents[2], documents[3])
    if "agent_id" not in doc_columns or "filename" not in doc_columns:
        return []
    agent_columns = _columns(session, agents[2], agents[3])
    owner = _pick(agent_columns, _OWNER_COLUMNS)
    if owner is None:
        return []
    workspace_filter = ""
    params = {"user_id": user_id, "limit": _LIMIT}
    if "workspace_id" in agent_columns:
        workspace_filter = "AND CAST(agents.workspace_id AS TEXT) = :workspace_id"
        params["workspace_id"] = workspace_id
    return _execute(
        session,
        f"""
        SELECT documents.filename
        FROM {documents[1]} AS documents
        JOIN {agents[1]} AS agents ON agents.id = documents.agent_id
        WHERE agents.{owner} = :user_id
          {workspace_filter}
        ORDER BY documents.created_at DESC
        LIMIT :limit
        """,
        params,
    )


def _catalog_rows(sessions, table: str, workspace_id: str, user_id: str | None) -> list[str]:
    found = _first_table(sessions, (table, (None,)))
    if found is None:
        return []
    session, qualified, name, schema = found
    columns = _columns(session, name, schema)
    name_col = _pick(columns, ("name", "full_name", "title"))
    if name_col is None:
        return []
    params: dict[str, Any] = {"workspace_id": workspace_id, "limit": _LIMIT}
    owner_filter = ""
    if user_id is not None:
        owner = _pick(columns, _OWNER_COLUMNS)
        if owner is None:
            return []
        owner_filter = f"AND assets.{owner} = :user_id"
        params["user_id"] = user_id
    if "workspace_id" in columns:
        return _execute(
            session,
            f"""
            SELECT assets.{name_col}
            FROM {qualified} AS assets
            WHERE CAST(assets.workspace_id AS TEXT) = :workspace_id
              {owner_filter}
            ORDER BY assets.updated_at DESC
            LIMIT :limit
            """,
            params,
        )
    join_sql, workspace_sql = _catalog_workspace_join(sessions, session, "assets")
    if join_sql is None:
        return []
    order_sql = "ORDER BY assets.updated_at DESC" if "updated_at" in columns else ""
    return _execute(
        session,
        f"""
        SELECT assets.{name_col}
        FROM {qualified} AS assets
        {join_sql}
        WHERE {workspace_sql}
          {owner_filter}
        {order_sql}
        LIMIT :limit
        """,
        params,
    )


def _workspace_table_rows(found, workspace_id: str, name_candidates: tuple[str, ...]) -> list[str]:
    session, qualified, table, schema = found
    columns = _columns(session, table, schema)
    name_col = _pick(columns, name_candidates)
    if name_col is None or "workspace_id" not in columns:
        return []
    order_sql = "ORDER BY updated_at DESC" if "updated_at" in columns else ""
    return _execute(
        session,
        f"""
        SELECT {name_col} FROM {qualified}
        WHERE CAST(workspace_id AS TEXT) = :workspace_id
        {order_sql}
        LIMIT :limit
        """,
        {"workspace_id": workspace_id, "limit": _LIMIT},
    )


def _owned_table_rows(found, workspace_id: str, identities, name_candidates: tuple[str, ...]) -> list[str]:
    session, qualified, table, schema = found
    columns = _columns(session, table, schema)
    name_col = _pick(columns, name_candidates)
    owner = _pick(columns, _OWNER_COLUMNS)
    if name_col is None or owner is None or "workspace_id" not in columns:
        return []
    identity_list = identities if isinstance(identities, list) else [str(identities)]
    params = {"workspace_id": workspace_id, "limit": _LIMIT, **_identity_params(identity_list)}
    workspace_filter = "AND CAST(workspace_id AS TEXT) = :workspace_id"
    order_sql = "ORDER BY updated_at DESC" if "updated_at" in columns else ""
    return _execute(
        session,
        f"""
        SELECT {name_col} FROM {qualified}
        WHERE {_identity_match_sql(owner, identity_list)}
          {workspace_filter}
        {order_sql}
        LIMIT :limit
        """,
        params,
    )


def _operational_dashboards(sessions, workspace_id: str, user_id: str | None) -> list[str]:
    dashboards = _first_table(sessions, ("dashboards", (None,)))
    catalog_dashboards = _first_table(sessions, ("catalog_dashboards", (None,)))
    if dashboards is None or catalog_dashboards is None or dashboards[0] is not catalog_dashboards[0]:
        return []
    session = dashboards[0]
    dash_columns = _columns(session, dashboards[2], dashboards[3])
    catalog_columns = _columns(session, catalog_dashboards[2], catalog_dashboards[3])
    if "id" not in dash_columns or "dashboard_id" not in catalog_columns or "name" not in dash_columns:
        return []
    join_sql, workspace_sql = _catalog_workspace_join(sessions, session, "catalog_dashboards")
    if join_sql is None:
        return []
    params: dict[str, Any] = {"workspace_id": workspace_id, "limit": _LIMIT}
    owner_filter = ""
    if user_id is not None:
        owner = _pick(dash_columns, _OWNER_COLUMNS) or _pick(catalog_columns, _OWNER_COLUMNS)
        if owner is None:
            return []
        owner_table = "dashboards" if owner in dash_columns else "catalog_dashboards"
        owner_filter = f"AND {owner_table}.{owner} = :user_id"
        params["user_id"] = user_id
    order_sql = "ORDER BY dashboards.updated_at DESC" if "updated_at" in dash_columns else ""
    return _execute(
        session,
        f"""
        SELECT dashboards.name
        FROM {dashboards[1]} AS dashboards
        JOIN {catalog_dashboards[1]} AS catalog_dashboards
          ON catalog_dashboards.dashboard_id = dashboards.id
        {join_sql}
        WHERE {workspace_sql}
          {owner_filter}
        {order_sql}
        LIMIT :limit
        """,
        params,
    )


def _volume_files(sessions, workspace_id: str, identities: list[str]) -> list[str]:
    files = _first_table(sessions, ("catalog_v2_volume_files", (None,)))
    volumes = _first_table(sessions, ("catalog_v2_volumes", (None,)))
    if files is None or volumes is None or files[0] is not volumes[0]:
        return []
    session = files[0]
    file_columns = _columns(session, files[2], files[3])
    volume_columns = _columns(session, volumes[2], volumes[3])
    owner = _pick(file_columns, _OWNER_COLUMNS)
    name_col = _pick(file_columns, ("file_name", "name", "file_path"))
    if owner is None or name_col is None or "volume_id" not in file_columns or "schema_id" not in volume_columns:
        return []
    join_sql, workspace_sql = _catalog_workspace_join(sessions, session, "volumes")
    if join_sql is None:
        return []
    owner_sql = _identity_match_sql(f"files.{owner}", identities)
    params = {"workspace_id": workspace_id, "limit": _LIMIT, **_identity_params(identities)}
    return _execute(
        session,
        f"""
        SELECT files.{name_col}
        FROM {files[1]} AS files
        JOIN {volumes[1]} AS volumes ON volumes.id = files.volume_id
        {join_sql}
        WHERE {owner_sql}
          AND {workspace_sql}
        LIMIT :limit
        """,
        params,
    )


def _ask_linked_chats(sessions, session, chat_table: str, name_col: str, workspace_id: str, identities: list[str]) -> list[str]:
    conversations = _first_table(sessions, ("ask_conversations", ("ai", None)))
    links = _first_table(sessions, ("ask_agent_sessions", ("ai", None)))
    if conversations is None or links is None or conversations[0] is not session or links[0] is not session:
        return []
    conv_columns = _columns(session, conversations[2], conversations[3])
    link_columns = _columns(session, links[2], links[3])
    if "user_id" not in conv_columns or "chat_session_id" not in link_columns or "conversation_id" not in link_columns:
        return []
    params = {"workspace_id": workspace_id, "limit": _LIMIT, **_identity_params(identities)}
    workspace_filter = ""
    if "workspace_id" in conv_columns:
        workspace_filter = "AND CAST(conversations.workspace_id AS TEXT) = :workspace_id"
    return _execute(
        session,
        f"""
        SELECT chats.{name_col}
        FROM {chat_table} AS chats
        JOIN {links[1]} AS links ON links.chat_session_id = chats.id
        JOIN {conversations[1]} AS conversations ON conversations.id = links.conversation_id
        WHERE {_identity_match_sql("conversations.user_id", identities)}
          {workspace_filter}
        ORDER BY chats.updated_at DESC
        LIMIT :limit
        """,
        params,
    )


def _private_agent_chats(sessions, session, chat_table: str, name_col: str, workspace_filter: str, params: dict, identities: list[str]) -> list[str]:
    agents = _first_table(sessions, ("agents", ("ai", None)))
    if agents is None or agents[0] is not session:
        return []
    agent_columns = _columns(session, agents[2], agents[3])
    owner = _pick(agent_columns, _OWNER_COLUMNS)
    if owner is None or "visibility" not in agent_columns:
        return []
    return _execute(
        session,
        f"""
        SELECT chats.{name_col}
        FROM {chat_table} AS chats
        JOIN {agents[1]} AS agents ON agents.id = chats.agent_id
        WHERE LOWER(CAST(agents.visibility AS TEXT)) = 'private'
          AND {_identity_match_sql(f"agents.{owner}", identities)}
          {workspace_filter}
        ORDER BY chats.updated_at DESC
        LIMIT :limit
        """,
        params,
    )


def _ask_conversation_titles(sessions, workspace_id: str, identities: list[str]) -> list[str]:
    conversations = _first_table(sessions, ("ask_conversations", ("ai", None)))
    if conversations is None:
        return []
    session, qualified, table, schema = conversations
    columns = _columns(session, table, schema)
    if "user_id" not in columns:
        return []
    name_col = _pick(columns, ("title", "name")) or "id"
    params = {"workspace_id": workspace_id, "limit": _LIMIT, **_identity_params(identities)}
    workspace_filter = ""
    if "workspace_id" in columns:
        workspace_filter = "AND CAST(workspace_id AS TEXT) = :workspace_id"
    order_sql = "ORDER BY updated_at DESC" if "updated_at" in columns else ""
    return _execute(
        session,
        f"""
        SELECT {name_col} FROM {qualified}
        WHERE {_identity_match_sql("user_id", identities)}
          {workspace_filter}
        {order_sql}
        LIMIT :limit
        """,
        params,
    )


def _unique(values: list[str]) -> list[str]:
    seen = []
    for value in values:
        if value not in seen:
            seen.append(value)
    return seen


def _identities(user: dict) -> list[str]:
    values = []
    for key in ("id", "email", "user_id"):
        value = user.get(key)
        if value is None:
            continue
        text_value = str(value).strip()
        if text_value and text_value not in values:
            values.append(text_value)
    return values


def _identity_params(identities: list[str]) -> dict[str, str]:
    params = {}
    for index, value in enumerate(identities):
        params[f"identity_{index}"] = value
        params[f"identity_{index}_lower"] = value.lower()
    return params


def _identity_match_sql(column: str, identities: list[str]) -> str:
    if not identities:
        return "0"
    parts = []
    for index, _value in enumerate(identities):
        parts.append(f"CAST({column} AS TEXT) = :identity_{index}")
        parts.append(f"LOWER(CAST({column} AS TEXT)) = :identity_{index}_lower")
    return (
        f"({column} IS NOT NULL AND TRIM(CAST({column} AS TEXT)) != '' AND ("
        + " OR ".join(parts)
        + "))"
    )


def _catalog_workspace_join(sessions, session: Session, asset_alias: str) -> tuple[str | None, str]:
    schemas = _first_table(sessions, ("catalog_v2_schemas", (None,)))
    catalogs = _first_table(sessions, ("catalog_v2_catalogs", (None,)))
    bindings = _first_table(sessions, ("catalog_v2_workspace_bindings", (None,)))
    if schemas is None or catalogs is None or schemas[0] is not session or catalogs[0] is not session:
        return None, ""
    schema_columns = _columns(session, schemas[2], schemas[3])
    asset_schema_col = "schema_id"
    join_sql = f"""
        JOIN {schemas[1]} AS schemas ON schemas.id = {asset_alias}.{asset_schema_col}
        JOIN {catalogs[1]} AS catalogs ON catalogs.id = schemas.catalog_id
    """
    workspace_parts = []
    catalog_columns = _columns(session, catalogs[2], catalogs[3])
    if "all_workspaces" in catalog_columns:
        workspace_parts.append(
            "CAST(catalogs.all_workspaces AS INTEGER) = 1 "
            "OR LOWER(CAST(catalogs.all_workspaces AS TEXT)) IN ('true', 't', '1')"
        )
    if bindings is not None and bindings[0] is session:
        workspace_parts.append(
            "EXISTS ("
            f"SELECT 1 FROM {bindings[1]} AS bindings "
            "WHERE bindings.catalog_id = catalogs.id "
            "AND CAST(bindings.workspace_id AS TEXT) = :workspace_id"
            ")"
        )
    if not workspace_parts:
        return None, ""
    if "schema_id" not in schema_columns and asset_alias:
        pass
    return join_sql, "(" + " OR ".join(workspace_parts) + ")"


def _is_notebook_task(task_key, task_type, task_definitions) -> bool:
    if task_type is not None and str(task_type).strip():
        return str(task_type).strip().lower() == "notebook"
    definitions = task_definitions
    if isinstance(definitions, str) and definitions.strip():
        try:
            definitions = json.loads(definitions)
        except Exception:
            definitions = None
    if isinstance(definitions, list):
        for item in definitions:
            if not isinstance(item, dict):
                continue
            if str(item.get("task_key") or "") != str(task_key or ""):
                continue
            return str(item.get("task_type") or "").strip().lower() == "notebook"
        return False
    key = str(task_key or "").lower()
    if "query" in key or "sql" in key:
        return False
    return "notebook" in key


def _query_joined(sessions, left, right, sql: str, params: dict) -> list[str]:
    left_found = _first_table(sessions, left)
    right_found = _first_table(sessions, right)
    if left_found is None or right_found is None:
        return []
    if left_found[0] is not right_found[0]:
        return []
    statement = sql.format(runs=left_found[1], jobs=right_found[1], left=left_found[1], right=right_found[1])
    return _execute(left_found[0], statement, params)


def _first_table(sessions, table_spec) -> tuple[Session, str, str, str | None] | None:
    table, schemas = table_spec
    for session, _owned in sessions:
        found = _locate_table(session, table, schemas)
        if found is not None:
            return found
    return None


def _locate_table(session: Session, table: str, schemas: tuple) -> tuple[Session, str, str, str | None] | None:
    try:
        bind = session.get_bind()
        inspector = inspect(bind)
        dialect = bind.dialect.name
    except Exception:
        return None
    for schema in schemas:
        try:
            names = inspector.get_table_names(schema=schema) if schema else inspector.get_table_names()
        except Exception:
            continue
        if table not in names:
            continue
        if dialect == "postgresql" and schema:
            qualified = f"{schema}.{table}"
        else:
            qualified = table
        return session, qualified, table, schema
    return None


def _columns(session: Session, table: str, schema: str | None = None) -> set[str]:
    try:
        inspector = inspect(session.get_bind())
        return {col["name"] for col in inspector.get_columns(table, schema=schema)}
    except Exception:
        try:
            inspector = inspect(session.get_bind())
            return {col["name"] for col in inspector.get_columns(table)}
        except Exception:
            return set()


def _pick(columns: set[str], candidates: tuple[str, ...]) -> str | None:
    for name in candidates:
        if name in columns:
            return name
    return None


def _execute(session: Session, sql: str, params: dict) -> list[str]:
    rows = _execute_rows(session, sql, params)
    values = []
    for row in rows:
        value = next(iter(row.values()), None)
        if value is None:
            continue
        values.append(str(value))
    return values


def _execute_rows(session: Session, sql: str, params: dict) -> list[dict[str, Any]]:
    try:
        with session.begin_nested():
            result = session.execute(text(sql), params)
            mappings = result.mappings().all()
    except Exception:
        return []
    return [dict(row) for row in mappings]
