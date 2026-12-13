"""Deterministic snippet text taken from a catalog asset."""

from __future__ import annotations

BODY_LIMIT = 2000
COLUMN_LIMIT = 12
KINDS = ("table", "query", "dashboard", "notebook")


def human_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def truncate_body(text: str, limit: int = BODY_LIMIT) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit]


def table_structural(full_name: str, columns: list[str]) -> str:
    shown = columns[:COLUMN_LIMIT]
    body = f"Table {full_name}. Columns: {', '.join(shown)}"
    if len(columns) > COLUMN_LIMIT:
        body += "…"
    return body


def compose_snippet(described: str | None, structural: str) -> tuple[str, str]:
    text = human_text(described)
    if text:
        return truncate_body(text), "described"
    return truncate_body(structural), "structural"
