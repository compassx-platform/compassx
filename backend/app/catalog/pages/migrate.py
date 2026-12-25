"""Copy ontology pages into catalog pages."""

from __future__ import annotations

import re
from uuid import uuid4

_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")


def slug_from_title(title: str) -> str:
    raw = re.sub(r"[^A-Za-z0-9_]+", "_", (title or "").strip())
    raw = raw.strip("_")
    if not raw or not raw[0].isalpha():
        raw = f"page_{raw}" if raw else "page"
    return raw[:63]


def unique_page_name(existing: set[str], title: str) -> str:
    base = slug_from_title(title)
    if not _IDENT.match(base):
        base = "page"
    if base not in existing:
        return base
    for index in range(2, 1000):
        suffix = f"_{index}"
        candidate = f"{base[: 63 - len(suffix)]}{suffix}"
        if candidate not in existing:
            return candidate
    return f"page_{uuid4().hex[:8]}"
