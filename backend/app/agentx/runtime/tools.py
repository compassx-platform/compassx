"""In-process AgentX tool stubs. This release returns stub results."""

from __future__ import annotations

from typing import Any

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "catalog.search",
            "description": "Search the workspace catalog.",
            "parameters": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "catalog.get",
            "description": "Get one catalog asset.",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "catalog.update",
            "description": "Update a catalog asset. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "title": {"type": "string"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sql.read",
            "description": "Run a read-only warehouse query.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sql.write",
            "description": "Run a warehouse write. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "jobs.list",
            "description": "List workspace jobs.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "jobs.run",
            "description": "Run a job. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "notebooks.run",
            "description": "Run a notebook. Requires approval.",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft.reply",
            "description": "Draft a reply without changing workspace state.",
            "parameters": {
                "type": "object",
                "properties": {"text": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "dashboards.list",
            "description": "List workspace dashboards.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "files.list",
            "description": "List workspace files.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "documents.list",
            "description": "List workspace documents.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "agents.list",
            "description": "List existing workspace agents.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search.workspace",
            "description": "Search workspace assets.",
            "parameters": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory.write",
            "description": "Save a private AgentX memory note.",
            "parameters": {
                "type": "object",
                "properties": {"note": {"type": "string"}},
            },
        },
    },
]

KNOWN_TOOLS = frozenset(tool["function"]["name"] for tool in TOOL_DEFINITIONS)


def definitions() -> list[dict[str, Any]]:
    return list(TOOL_DEFINITIONS)


def execute(name: str, arguments: Any = None, user: dict | None = None, db=None, **kwargs) -> dict[str, Any]:
    """Run an in-process stub. Does not start containers or remote runtimes."""
    if name not in KNOWN_TOOLS:
        raise ValueError(f"Unknown tool: {name}")
    payload = arguments if isinstance(arguments, dict) else {}
    if name == "memory.write":
        return _write_memory(payload, user=user, db=db)
    return {
        "ok": True,
        "stub": True,
        "tool": name,
        "arguments": payload,
    }


def _write_memory(arguments: dict[str, Any], user: dict | None, db) -> dict[str, Any]:
    note = str(arguments.get("note") or "").strip()
    if not note:
        raise ValueError("Memory note is empty.")
    if db is None or not user:
        return {"ok": True, "stub": True, "tool": "memory.write", "arguments": arguments}
    from app.agentx.models import AgentXMemory, AgentXProfile

    profile = (
        db.query(AgentXProfile)
        .filter(
            AgentXProfile.workspace_id == user.get("workspace_id"),
            AgentXProfile.user_id == user.get("id"),
        )
        .one_or_none()
    )
    if profile is None:
        raise ValueError("profile not found")
    row = AgentXMemory(
        workspace_id=user["workspace_id"],
        user_id=user["id"],
        profile_id=profile.id,
        note=note,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"ok": True, "id": row.id, "note": row.note}
