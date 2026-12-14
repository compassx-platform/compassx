"""Save one markdown plan. Plan mode is the only caller, and this does not start the work."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.agents.services.agent.tools.base_tool import BaseTool, ToolResult
from app.models.agents import Agent

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class WritePlanTool(BaseTool):
    def __init__(self, session_id: int | None = None):
        self.session_id = session_id

    @property
    def key(self) -> str:
        return "write_plan"

    @property
    def name(self) -> str:
        return "Write Plan"

    @property
    def description(self) -> str:
        return (
            "Save one markdown plan for this chat. Does not change data and does not start the work. "
            "The person reviews the markdown and chooses Build."
        )

    @property
    def input_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "kebab-case name, such as remove-permit-fields"},
                "content": {"type": "string", "description": "The full markdown plan"},
            },
            "required": ["name", "content"],
        }

    def execute(self, args: dict[str, Any], agent: Agent, db: Session) -> ToolResult:
        raw = str(args.get("name") or "").strip().replace("\\", "/").split("/")[-1]
        if raw.endswith(".md"):
            raw = raw[:-3]
        if not _NAME.fullmatch(raw):
            return ToolResult(ok=False, error="Plan name must be kebab-case.")
        content = str(args.get("content") or "")
        if not content.strip():
            return ToolResult(ok=False, error="A plan needs markdown content.")
        heading = ""
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                heading = stripped.lstrip("#").strip()
                break
        return ToolResult(
            ok=True,
            result={
                "name": raw,
                "title": heading or raw,
                "content": content,
                "session_id": self.session_id,
            },
        )
