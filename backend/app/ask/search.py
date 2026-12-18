"""Match a question to the assets and snippets the caller can already open."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TOKEN = re.compile(r"[a-z0-9]+")
_VERSION = re.compile(r"v(\d+(?:\.\d+)*)", re.IGNORECASE)
_STOP = frozenset(
    {
        "data",
        "last",
        "days",
        "day",
        "over",
        "the",
        "what",
        "how",
        "for",
        "with",
        "is",
        "are",
        "was",
        "this",
        "that",
        "from",
        "and",
    }
)
_DOMAINS = ("wind", "solar")
DISPLAY_CAP = 15
SNIPPET_CAP = 20
QUERY_TABLE_CAP = 40


@dataclass
class AssetHit:
    id: str
    name: str
    detail: str = ""


@dataclass
class SnippetHit:
    id: str
    title: str
    line: str


@dataclass
class TableContext:
    full_name: str
    comment: str
    columns: list[dict] = field(default_factory=list)


@dataclass
class SearchBundle:
    dashboards: list[AssetHit] = field(default_factory=list)
    agents: list[AssetHit] = field(default_factory=list)
    tables: list[AssetHit] = field(default_factory=list)
    notebooks: list[AssetHit] = field(default_factory=list)
    snippets: list[SnippetHit] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    query_tables: list[TableContext] = field(default_factory=list)


def tokens(text: str) -> list[str]:
    words = _TOKEN.findall((text or "").lower())
    return [word for word in words if len(word) > 3 and word not in _STOP]


def overlap(question: str, fields: list[str]) -> int:
    needed = tokens(question)
    if not needed:
        return 0
    blob = " ".join(fields).lower()
    return sum(1 for token in needed if token in blob)


def named_domains(text: str) -> set[str]:
    words = set(tokens(text))
    return {domain for domain in _DOMAINS if domain in words}


def dashboard_matches(question: str, hit: AssetHit, snippets: list[SnippetHit]) -> bool:
    """A dashboard matches the question, or the domain named by a snippet that matches it."""
    asked = named_domains(question)
    name = hit.name.lower()
    if asked and not any(domain in name for domain in asked) and any(domain in name for domain in _DOMAINS):
        return False
    if overlap(question, [hit.name, hit.detail]) > 0:
        return True
    rare = tokens(question)
    domains = asked or set(_DOMAINS)
    for snippet in snippets:
        blob = f"{snippet.title} {snippet.line}".lower()
        if not any(token in blob for token in rare):
            continue
        for domain in domains:
            if domain in blob and domain in name:
                return True
    return False


def rank_hits(question: str, hits: list[AssetHit], limit: int) -> tuple[list[AssetHit], int]:
    scored = [(overlap(question, [hit.name, hit.detail]), hit) for hit in hits]
    matched = [hit for score, hit in scored if score > 0]
    matched.sort(key=lambda hit: (-overlap(question, [hit.name, hit.detail]), hit.name.lower()))
    return matched[:limit], len(matched)


def first_line(body: str) -> str:
    line = (body or "").strip().splitlines()[0] if (body or "").strip() else ""
    return line[:240]


def rank_snippets(question: str, snippets: list[SnippetHit]) -> list[SnippetHit]:
    needed = tokens(question)
    def score(hit: SnippetHit) -> int:
        blob = f"{hit.title} {hit.line}".lower()
        if not needed:
            return 0
        return sum(1 for token in needed if token in blob)

    ordered = sorted(snippets, key=lambda hit: (-score(hit), hit.title.lower()))
    if needed:
        ordered = [hit for hit in ordered if score(hit) > 0] or ordered
    return ordered[:SNIPPET_CAP]


def page_context_line(title: str, description: str | None = None) -> str:
    clean_title = (title or "").strip()
    clean_description = (description or "").strip()
    if clean_description:
        return f"{clean_title}: {clean_description}"[:240]
    return clean_title[:240]


def rank_ask_snippets(
    question: str,
    pages: list,
    ranked_snippets: list,
    hits_by_snippet_id: dict[str, SnippetHit],
    pages_by_id: dict[str, object],
) -> list[SnippetHit]:
    """Order snippet-bundle lines: visible Pages first, then snippets, via rank_context."""
    from app.ontology.context.search import rank_context

    if not tokens(question):
        return []

    try:
        ranked = rank_context(question, pages, ranked_snippets)
    except Exception:
        return rank_snippets(question, list(hits_by_snippet_id.values()))

    if not ranked:
        return []

    ordered: list[SnippetHit] = []
    for hit in ranked:
        if hit["kind"] == "page":
            page = pages_by_id.get(hit["id"])
            if page is None:
                continue
            ordered.append(
                SnippetHit(
                    id=f"page:{hit['id']}",
                    title=hit.get("title") or getattr(page, "title", "") or "",
                    line=page_context_line(
                        getattr(page, "title", "") or "",
                        getattr(page, "description", None),
                    ),
                )
            )
        elif hit["kind"] == "snippet":
            snippet_hit = hits_by_snippet_id.get(str(hit["id"]))
            if snippet_hit is not None:
                ordered.append(snippet_hit)
    return ordered


def _version_key(name: str) -> tuple[int, ...]:
    found = _VERSION.findall(name or "")
    if not found:
        return ()
    return tuple(int(part) for part in found[-1].split("."))


def _stem(name: str) -> str:
    return _VERSION.sub("", name or "").strip(" -–").lower()


def prefer_versions(hits: list[AssetHit]) -> list[AssetHit]:
    groups: dict[str, list[AssetHit]] = {}
    for hit in hits:
        groups.setdefault(_stem(hit.name), []).append(hit)
    chosen: list[AssetHit] = []
    for items in groups.values():
        chosen.append(max(items, key=lambda hit: _version_key(hit.name)))
    chosen.sort(key=lambda hit: hit.name.lower())
    return chosen


def narrow_dashboards(question: str, dashboards: list[AssetHit], snippets: list[SnippetHit]) -> list[AssetHit]:
    rare = [token for token in tokens(question) if token not in {"monitoring", "observability", "engineering"}]
    matched = []
    for snippet in snippets:
        blob = f"{snippet.title} {snippet.line}".lower()
        if any(token in blob for token in rare):
            matched.append(snippet)
    pool = matched or snippets
    domains = named_domains(question)
    if len(domains) != 1:
        domains = set()
        for snippet in pool:
            blob = f"{snippet.title} {snippet.line}".lower()
            domains.update(domain for domain in _DOMAINS if domain in blob)
    kept = dashboards
    if len(domains) == 1:
        other = set(_DOMAINS) - domains
        filtered = [hit for hit in dashboards if not any(name in hit.name.lower() for name in other)]
        if filtered:
            kept = filtered
    return prefer_versions(kept)
