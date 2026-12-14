"""read_skill tool — reads the full content of an attached skill by name."""

from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from app.models.agents import Agent
from app.agents.services.agent.tools.base_tool import BaseTool, ToolResult


class ReadSkillTool(BaseTool):
    key = "read_skill"
    name = "Read Skill"
    description = (
        "Retrieve one file from an attached skill. Omit path to read SKILL.md. "
        "Pass a relative path such as references/guide.md to open another file in the package."
    )
    is_async = False
    input_schema = {
        "type": "object",
        "properties": {
            "skill_name": {
                "type": "string",
                "description": "The exact name of the skill to read",
            },
            "name": {
                "type": "string",
                "description": "The exact name of the skill to read",
            },
            "path": {
                "type": "string",
                "description": "Relative file path inside the skill. Defaults to SKILL.md.",
            },
        },
        "required": [],
    }

    def execute(self, args: dict[str, Any], agent: Agent, db: Session) -> ToolResult:
        from app.agents.skills.package import (
            SkillPackageError,
            read_package_file,
            runtime_agent_type_from_context,
            visible_skills,
        )

        skill_name = str(args.get("skill_name") or args.get("name") or "").strip()
        if not skill_name:
            return ToolResult(ok=False, error="skill_name argument is required")
        context = args.get("context") if isinstance(args.get("context"), dict) else None
        agent_type = runtime_agent_type_from_context(db, context)
        match = None
        for skill in visible_skills(db, agent, agent_type):
            if skill.name.lower() == skill_name.lower():
                match = skill
                break
        if match is None:
            return ToolResult(
                ok=False,
                error=f"Skill '{skill_name}' is not attached to this agent or is not found.",
            )
        try:
            path, content = read_package_file(db, match, args.get("path"))
        except SkillPackageError as exc:
            return ToolResult(ok=False, error=str(exc))
        return ToolResult(
            ok=True,
            result={
                "name": match.name,
                "description": match.description,
                "path": path,
                "body": content,
                "content": content,
                "version": match.version,
                "updated_at": match.updated_at.isoformat() if match.updated_at else None,
            },
        )
