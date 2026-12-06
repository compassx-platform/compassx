"""Request Router Service classifying user requests per Part B1."""

from __future__ import annotations

import re
from typing import Any, Dict, Literal, Optional
from app.agents.schemas.agent_manifest import AgentManifest

RequestCategory = Literal["informational", "single_action", "multi_stage_build"]


class RequestRouter:
    """Classifies incoming user messages before agent invocation."""

    MULTI_STAGE_VERBS = {"build", "create", "set up", "setup", "implement", "construct", "deploy"}
    MULTI_STAGE_NOUNS = {"pipeline", "dag", "medallion", "architecture", "suite", "system", "tables", "notebooks"}
    INFORMATIONAL_VERBS = {"show", "list", "check", "explain", "get", "describe", "what is", "where is", "how to"}

    def classify_request(
        self,
        user_message: str,
        conversation_context: Optional[Dict[str, Any]] = None,
        agent_manifest: Optional[AgentManifest] = None,
    ) -> RequestCategory:
        manifest = agent_manifest or AgentManifest()

        # D10/B1: If planning is disabled, multi_stage_build is not reachable
        if not manifest.capabilities.planning.enabled:
            # Distinguish informational vs single_action
            lower_msg = user_message.lower()
            if any(verb in lower_msg for verb in self.INFORMATIONAL_VERBS):
                return "informational"
            return "single_action"

        lower_msg = user_message.lower()

        # Heuristic 1: Verbs like "build", "create", "implement" + multi-stage nouns -> multi_stage_build
        has_multi_verb = any(re.search(rf"\b{verb}\b", lower_msg) for verb in self.MULTI_STAGE_VERBS)
        has_multi_noun = any(re.search(rf"\b{noun}\b", lower_msg) for noun in self.MULTI_STAGE_NOUNS)

        if has_multi_verb and has_multi_noun:
            return "multi_stage_build"

        # Heuristic 2: Read-only single noun target + single verb (show, list, check, explain) -> informational
        has_info_verb = any(re.search(rf"\b{verb}\b", lower_msg) for verb in self.INFORMATIONAL_VERBS)
        if has_info_verb and not has_multi_verb:
            return "informational"

        # Default fallback
        return "single_action"


_BEFORE_PLAN = {
    "create_plan",
    "get_plan",
    "sql_warehouse",
    "list_available_skills",
    "read_skill",
    "fetch_attachment",
}
_BEFORE_PLAN_PREFIXES = ("list_", "get_", "search_", "describe_", "read_", "inspect_", "sample_")


def tool_allowed_before_plan(tool_name: str) -> bool:
    """Discovery and create_plan are allowed. Writes wait until the plan is accepted."""
    name = (tool_name or "").strip()
    if name in _BEFORE_PLAN:
        return True
    lowered = name.lower()
    return any(lowered.startswith(prefix) for prefix in _BEFORE_PLAN_PREFIXES)


def planning_instruction(category: str) -> str:
    """Tell the model to stop at the plan when this turn is a multi-stage build."""
    if category != "multi_stage_build":
        return ""
    return (
        "\n\n---\n\n## PLANNING STEP\n"
        "This request is a multi-stage build. In this turn:\n"
        "1. Call create_plan with the person's goal and an ordered steps list. "
        "Each step needs a description and a verification.\n"
        "2. Stop after create_plan. Do not call get_next_step or mark_step, and do not create or change assets.\n"
        "3. The person accepts or rejects the plan in the chat. Execution starts on the next turn.\n"
    )
