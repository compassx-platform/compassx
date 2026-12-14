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


_PLAN_RESEARCH = {
    "search_assets",
    "rag_search",
    "list_available_skills",
    "read_skill",
    "fetch_attachment",
    "write_plan",
}
_PLAN_WRITE_WORDS = ("save", "delete", "update", "create", "remove", "publish", "transition", "write")
_PLAN_READ_WORDS = ("list", "get", "search", "read", "describe", "inspect", "sample")


def plan_mode_allows(tool_name: str) -> bool:
    """Plan mode may research and save the markdown plan. It may not change data."""
    name = (tool_name or "").strip()
    if name in _PLAN_RESEARCH:
        return True
    lowered = name.lower()
    if any(word in lowered for word in _PLAN_WRITE_WORDS):
        return False
    return any(word in lowered for word in _PLAN_READ_WORDS)


def plan_mode_prompt() -> str:
    """Tell the model to write a reviewable markdown plan and stop."""
    return (
        "\n\n---\n\n## PLAN MODE\n"
        "Research with the read tools you have, then call write_plan once. "
        "Pass a kebab-case name and the full markdown. "
        "The markdown is the plan the person will read and edit. "
        "Include the change and a short to-do list. "
        "Do not change data and do not start the work. "
        "Keep the Thought to one or two sentences.\n"
    )
