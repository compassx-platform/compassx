"""Turn one utterance into a short stream of CompassX action lines.

Navigation phrases return immediately. Anything else is offered to the
workspace model as one command per line, and each admitted line is yielded
as soon as the model finishes it. When the model is absent or writes nothing
the gate can run, a local reading of the same utterance is used.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass

from app.voice.lines import PLACES, Action, admit, is_stop, parse_line, spoken_place, spoken_words

logger = logging.getLogger(__name__)

MAX_LINES = 6
_QUESTION = re.compile(r"\b(what|how|why|when|who|which|where)\b|\?")
_MUTATION = re.compile(r"\b(delete|drop|remove|publish|erase|destroy|overwrite|truncate)\b", re.IGNORECASE)
_VERSION = re.compile(r"v(\d+(?:\.\d+)*)", re.IGNORECASE)
_GENERIC = {
    "data",
    "dashboard",
    "dashboards",
    "notebook",
    "notebooks",
    "table",
    "tables",
    "agent",
    "agents",
    "page",
    "report",
}
_KIND_WORD = {
    "dashboard": "dashboard",
    "dashboards": "dashboard",
    "notebook": "notebook",
    "notebooks": "notebook",
    "table": "table",
    "tables": "table",
    "agent": "agent",
    "agents": "agent",
}
_PLACE_LABEL = {
    "home": "Home",
    "notebooks": "Notebooks",
    "dashboards": "Dashboards",
    "catalog": "the data catalog",
    "sql": "the SQL editor",
    "jobs": "Jobs",
    "agents": "Agents",
    "runtime": "Agent Runtime",
    "monitoring": "Monitoring",
}


@dataclass
class VoiceAsset:
    kind: str
    id: str
    title: str
    path: str = ""


def _allowed(assets: Iterable[VoiceAsset]) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {kind: set() for kind in ("dashboard", "notebook", "agent", "table")}
    for asset in assets:
        found.setdefault(asset.kind, set()).add(asset.id)
    return found


def _finish(title: str, actions: list[Action]) -> list[Action]:
    actions.append(Action("done", text=title))
    return actions


def place_actions(place: str) -> list[Action]:
    label = _PLACE_LABEL.get(place, place)
    return _finish(f"Opened {label}", [Action("say", text=f"Opening {label}"), Action("go", place=place)])


def _name_words(title: str) -> str:
    return spoken_words(title)


def _version_key(title: str) -> tuple[int, ...]:
    found = _VERSION.findall(title or "")
    if not found:
        return ()
    return tuple(int(part) for part in found[-1].split("."))


def _stem(title: str) -> str:
    return _VERSION.sub("", title or "").strip(" -–").lower()


def _prefer_versions(assets: list[VoiceAsset]) -> list[VoiceAsset]:
    groups: dict[str, list[VoiceAsset]] = {}
    for asset in assets:
        groups.setdefault(_stem(asset.title), []).append(asset)
    return [max(items, key=lambda item: _version_key(item.title)) for items in groups.values()]


def _kind_hint(text: str) -> str:
    words = set(spoken_words(text).split())
    for word, kind in _KIND_WORD.items():
        if word in words:
            return kind
    return ""


def _matches(text: str, assets: list[VoiceAsset]) -> list[VoiceAsset]:
    blob = set(spoken_words(text).split())
    hint = _kind_hint(text)
    pool = [asset for asset in assets if asset.kind == hint] if hint else list(assets)
    if hint and not pool:
        pool = list(assets)
    scored: list[tuple[int, VoiceAsset]] = []
    for asset in pool:
        parts = [part for part in _name_words(asset.title).split() if len(part) > 3 and part not in _GENERIC]
        score = sum(1 for part in parts if part in blob)
        if score:
            scored.append((score, asset))
    if not scored:
        return []
    best = max(score for score, _asset in scored)
    return _prefer_versions([asset for score, asset in scored if score == best])


def _one(matches: list[VoiceAsset]) -> VoiceAsset | None:
    if len(matches) == 1:
        return matches[0]
    titles = {_name_words(asset.title) for asset in matches}
    if len(titles) == 1 and matches:
        return max(matches, key=lambda asset: asset.title)
    return None


def fallback_plan(text: str, assets: list[VoiceAsset]) -> list[Action]:
    """Lines for an utterance the model did not answer."""
    cleaned = " ".join((text or "").split())
    if not cleaned or is_stop(cleaned):
        return []
    place = spoken_place(cleaned)
    if place in PLACES:
        return place_actions(place)
    if _MUTATION.search(cleaned):
        return _finish(
            "Writes wait",
            [Action("say", text="Voice can open pages and ask questions. It does not change data.")],
        )
    if _QUESTION.search(cleaned):
        return _finish("Asked Nova", [Action("say", text="Asking Nova"), Action("ask", text=cleaned)])
    matches = _matches(cleaned, assets)
    chosen = _one(matches)
    if chosen is not None:
        return _finish(
            f"Opened {chosen.title}",
            [
                Action("say", text=f"Opening {chosen.title}"),
                Action("open", kind=chosen.kind, id=chosen.id, title=chosen.title, path=chosen.path),
            ],
        )
    if len(matches) > 1:
        names = ", ".join(asset.title for asset in matches[:3])
        return _finish("Need one match", [Action("say", text=f"Several matches: {names}")])
    return _finish("Asked Nova", [Action("say", text="Asking Nova"), Action("ask", text=cleaned)])


def prompt(text: str, assets: list[VoiceAsset], route: str, asset: str) -> tuple[str, str]:
    rows = []
    for item in assets[:40]:
        rows.append(f"{item.kind} {item.id} {item.title}")
    listing = "\n".join(rows) or "(none)"
    system = (
        "You operate CompassX by writing command lines. Each finished line runs immediately. "
        "Reply with command lines only, one per line, no prose. "
        "Do not reason. The first characters are the command.\n"
        "go home|notebooks|dashboards|catalog|sql|jobs|agents|runtime|monitoring\n"
        'open dashboard ID "Name"\n'
        'open notebook ID "Name"\n'
        'open table "catalog.schema.table"\n'
        'open agent ID "Name"\n'
        'ask "the user question"\n'
        'say "short status"\n'
        'done "summary"\n'
        "Use only ids from the asset list. Open when the user names one asset. "
        "Ask when they want an answer, a number, or a comparison. "
        "Never publish, delete, edit, run a job, or invent an id. At most 4 lines. End with done."
    )
    user = f"Page: {route or 'unknown'}\nOpen asset: {asset or 'none'}\nAssets:\n{listing}\n\nUtterance: {text}"
    return system, user


async def actions_from_text(chunks: AsyncIterator[str], assets: list[VoiceAsset]) -> AsyncIterator[Action]:
    """Yield each admitted line as soon as its newline arrives."""
    allowed = _allowed(assets)
    buffer = ""
    count = 0
    async for chunk in chunks:
        buffer += chunk or ""
        while "\n" in buffer:
            raw, buffer = buffer.split("\n", 1)
            action = admit(parse_line(raw), allowed)
            if action is None:
                continue
            if action.verb == "open":
                action = _with_path(action, assets)
            yield action
            count += 1
            if action.verb == "done" or count >= MAX_LINES:
                return
    tail = admit(parse_line(buffer), allowed)
    if tail is not None and count < MAX_LINES:
        if tail.verb == "open":
            tail = _with_path(tail, assets)
        yield tail


def _with_path(action: Action, assets: list[VoiceAsset]) -> Action:
    for asset in assets:
        if asset.kind == action.kind and asset.id == action.id:
            action.path = asset.path
            if not action.title:
                action.title = asset.title
            break
    return action


@dataclass
class Trace:
    """One step of a voice turn, safe to show in the page."""

    step: str
    status: str
    detail: str
    model: str = ""

    def public(self) -> dict:
        return {"step": self.step, "status": self.status, "detail": self.detail[:300], "model": self.model}


def _safe_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    text = re.sub(r"sk-[A-Za-z0-9_\-]{8,}", "sk-…", text)
    return " ".join(text.split())[:300]


async def stream_plan(
    text: str,
    assets: list[VoiceAsset],
    *,
    route: str = "",
    asset: str = "",
    model: str = "",
    model_detail: str = "",
    model_text: AsyncIterator[str] | None = None,
) -> AsyncIterator[Action | Trace]:
    cleaned = " ".join((text or "").split())
    if not cleaned or is_stop(cleaned):
        return
    place = spoken_place(cleaned)
    if place in PLACES:
        yield Trace("model", "skipped", "Navigation phrase. No model was called.", model)
        for action in place_actions(place):
            yield action
        return
    if _MUTATION.search(cleaned):
        yield Trace("model", "skipped", "Refused before a model call. Voice does not change data.", model)
        for action in fallback_plan(cleaned, assets):
            yield action
        return
    if _QUESTION.search(cleaned):
        yield Trace("model", "skipped", "Question. No planner model was called.", model)
        for action in fallback_plan(cleaned, assets):
            yield action
        return
    produced = False
    try:
        if model_text is None:
            yield Trace("model", "skipped", model_detail or "No voice model is set in workspace settings.", model)
        else:
            yield Trace("model", "calling", model_detail or "Waiting for command lines.", model)
            async for action in actions_from_text(model_text, assets):
                produced = True
                yield action
                if action.verb == "done":
                    yield Trace("model", "ok", "The model returned command lines.", model)
                    return
    except Exception as exc:
        logger.exception("Voice planner model failed")
        yield Trace("model", "failed", _safe_error(exc), model)
    if produced:
        yield Trace("model", "ok", "The model returned command lines.", model)
        return
    if not produced:
        yield Trace("fallback", "used", "The model did not return commands. A local reading chose the actions.", model)
        for action in fallback_plan(cleaned, assets):
            yield action
