"""list_available_skills tool — lists skills attached to the current agent."""

from __future__ import annotations

from typing import Any
from sqlalchemy.orm import Session

from app.models.agents import Agent
from app.agents.services.agent.tools.base_tool import BaseTool, ToolResult


class ListAvailableSkillsTool(BaseTool):
    key = "list_available_skills"
    name = "List Available Skills"
    description = (
        "Discover the procedural instructions and skills attached to this agent. "
        "Returns a list of skills containing their name, description, trigger hints, and version. "
        "Use this tool to see what specialized procedures are available before executing one."
    )
    is_async = False
    input_schema = {
        "type": "object",
        "properties": {
            "search": {
                "type": "string",
                "description": "Optional search term to filter available skills by name or description",
            }
        },
        "required": [],
    }

    def execute(self, args: dict[str, Any], agent: Agent, db: Session) -> ToolResult:
        from app.agents.skills.package import runtime_agent_type_from_context, visible_skills

        context = args.get("context") if isinstance(args.get("context"), dict) else None
        agent_type = runtime_agent_type_from_context(db, context)
        search = (args.get("search") or "").strip().lower()
        results = []
        for skill in visible_skills(db, agent, agent_type):
            if search and search not in skill.name.lower() and search not in (skill.description or "").lower():
                continue
            results.append({
                "id": skill.id,
                "name": skill.name,
                "description": skill.description,
                "trigger_hints": skill.trigger_hints,
                "version": skill.version,
            })
        results.sort(key=lambda item: (item["name"] or "").lower())
        return ToolResult(ok=True, result={"skills": results})
