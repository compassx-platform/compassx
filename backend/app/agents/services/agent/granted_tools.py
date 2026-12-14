"""Decide which platform tools a turn may use.

An agent receives the tools it was given. A catalog volume is file storage,
so volume_files is available on every turn. Notebooks, Python, and the SQL
warehouse stay off unless that agent was given them.
"""

from __future__ import annotations

VOLUME_TOOL_NAME = "volume_files"


def extend_with_platform_tools(assigned: list[str]) -> list[str]:
    keys = list(assigned)
    if VOLUME_TOOL_NAME not in keys:
        keys.append(VOLUME_TOOL_NAME)
    return keys
