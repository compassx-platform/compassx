"""Names a chat from its first message when the session has no real title."""

from __future__ import annotations

_PLACEHOLDER_TITLES = {"new conversation"}


def session_needs_title(title: str | None, session_id: int) -> bool:
    text = title.strip() if isinstance(title, str) else ""
    if not text:
        return True
    lowered = text.lower()
    if lowered in _PLACEHOLDER_TITLES:
        return True
    return lowered == f"session #{session_id}"


def title_from_message(text: str) -> str:
    compact = " ".join((text or "").replace("\r", " ").replace("\n", " ").split())
    return compact[:80].strip()
