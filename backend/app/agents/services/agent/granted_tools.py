"""Decide which platform tools a turn may use.

An agent receives the tools it was given. A catalog volume is file storage,
so volume_files is available on every turn. Notebooks, Python, and the SQL
warehouse stay off unless that agent was given them.
"""

from __future__ import annotations

PLAN_TOOL_NAMES = (
    "create_plan",
    "get_plan",
    "get_next_step",
    "mark_step",
    "append_correction",
    "escalate_to_plan",
)
VOLUME_TOOL_NAME = "volume_files"


def plan_work_instruction(enabled_tool_keys: list[str]) -> str:
    if "notebook_manager" in enabled_tool_keys:
        return (
            "Perform the ACTUAL work for that step. When creating notebooks or assets, use the registered catalogs "
            "and pass complete code into notebook_manager. Execute the notebook cells before marking the step done."
        )
    return (
        "Perform the ACTUAL work for that step with the tools this agent was given. "
        "Store a document in a catalog volume with volume_files. A volume is a folder of files and does not use the SQL warehouse. "
        "Do not open or create a notebook."
    )


def extend_with_platform_tools(assigned: list[str]) -> list[str]:
    keys = list(assigned)
    for name in PLAN_TOOL_NAMES:
        if name not in keys:
            keys.append(name)
    if VOLUME_TOOL_NAME not in keys:
        keys.append(VOLUME_TOOL_NAME)
    return keys
