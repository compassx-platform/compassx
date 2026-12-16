"""Command lines the voice planner may emit, and the gate that admits them.

A line runs as soon as it is complete. The gate admits navigation, opening an
asset the caller can already browse, a question for the existing agent, and
short status text. Publish, delete, edit, and job runs are not lines in this
slice, so a model that writes them is ignored.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

PLACES = ("home", "notebooks", "dashboards", "catalog", "sql", "jobs", "agents", "runtime", "monitoring")

PLACE_ALIASES = {
    "home": "home",
    "notebook": "notebooks",
    "notebooks": "notebooks",
    "dashboard": "dashboards",
    "dashboards": "dashboards",
    "catalog": "catalog",
    "data catalog": "catalog",
    "sql": "sql",
    "sql editor": "sql",
    "warehouse": "sql",
    "sql warehouse": "sql",
    "job": "jobs",
    "jobs": "jobs",
    "agent": "agents",
    "agents": "agents",
    "nova": "agents",
    "runtime": "runtime",
    "agent runtime": "runtime",
    "monitoring": "monitoring",
}

_PREFIXES = (
    "move to the ",
    "move to ",
    "move ",
    "navigate to the ",
    "navigate to ",
    "navigate ",
    "take me to the ",
    "take me to ",
    "go to the ",
    "go to ",
    "go ",
    "open the ",
    "open ",
    "show me the ",
    "show me ",
    "show the ",
    "show ",
)
_FILLERS = {
    "so",
    "please",
    "thanks",
    "thank",
    "you",
    "the",
    "a",
    "an",
    "to",
    "me",
    "my",
    "just",
    "now",
    "ok",
    "okay",
    "hey",
    "hi",
    "um",
    "uh",
    "page",
}
# Words that can sit around one place name without turning the utterance into
# an asset open or a question. FreeFall runs this kind of command with no model.
_GLUE = _FILLERS | {
    "could",
    "would",
    "can",
    "will",
    "should",
    "i",
    "we",
    "want",
    "like",
    "see",
    "switch",
    "change",
    "head",
    "send",
    "bring",
    "visit",
    "take",
    "over",
    "this",
    "that",
    "screen",
    "current",
    "workspace",
    "list",
    "view",
    "onto",
    "into",
    "towards",
    "toward",
    "us",
    "our",
    "lets",
    "let",
    "up",
    "around",
    "across",
    "back",
    "from",
    "here",
    "open",
    "show",
    "go",
    "move",
    "navigate",
    "for",
}
_QUESTION = re.compile(r"\b(what|how|why|when|who|which|where)\b|\?")
_MUTATION = re.compile(r"\b(delete|drop|remove|publish|erase|destroy|overwrite|truncate)\b", re.IGNORECASE)
_ALIAS_KEYS = tuple(sorted(PLACE_ALIASES, key=len, reverse=True))

_GO = re.compile(rf"^go ({'|'.join(PLACES)})$")
_OPEN = re.compile(r'^open (dashboard|notebook|agent) ([A-Za-z0-9_.:-]{1,200}) "([^"\n]{1,200})"$')
_TABLE = re.compile(r'^open table "([^"\n]{1,300})"$')
_SPOKEN = re.compile(r'^(ask|say|done) "([^"\n]{1,500})"$')
_NUMBERED = re.compile(r"^(?:\d+[\).\]]\s+|[-*]\s+)")


@dataclass
class Action:
    verb: str
    place: str = ""
    kind: str = ""
    id: str = ""
    title: str = ""
    path: str = ""
    text: str = ""

    def public(self) -> dict:
        return asdict(self)


def spoken_words(text: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower())
    return re.sub(r"\s+", " ", words).strip()


def _without_prefix(words: str) -> str:
    for prefix in _PREFIXES:
        if words.startswith(prefix):
            return words[len(prefix) :].strip()
    return words


def _without_fillers(words: str) -> str:
    return " ".join(part for part in words.split() if part not in _FILLERS)


def _one_place(words: str) -> str | None:
    """One known place surrounded only by navigation glue, or None."""
    parts = words.split()
    found: list[str] = []
    index = 0
    while index < len(parts):
        matched = ""
        for key in _ALIAS_KEYS:
            size = len(key.split())
            if parts[index : index + size] == key.split():
                matched = key
                break
        if matched:
            found.append(PLACE_ALIASES[matched])
            index += len(matched.split())
            continue
        if parts[index] not in _GLUE:
            return None
        index += 1
    places = set(found)
    if len(places) != 1:
        return None
    return next(iter(places))


def spoken_place(text: str) -> str | None:
    """A navigation phrase that never needs a model, or None."""
    if _QUESTION.search(text or "") or _MUTATION.search(text or ""):
        return None
    words = _without_prefix(spoken_words(text))
    place = PLACE_ALIASES.get(words)
    if place:
        return place
    place = PLACE_ALIASES.get(_without_prefix(_without_fillers(words)))
    if place:
        return place
    return _one_place(spoken_words(text))


def is_stop(text: str) -> bool:
    return spoken_words(text) in {"stop", "cancel", "never mind", "nevermind"}


def parse_line(raw: str) -> Action | None:
    line = _NUMBERED.sub("", (raw or "").strip())
    if not line or line.startswith("```"):
        return None
    if match := _GO.match(line):
        return Action("go", place=match.group(1))
    if match := _OPEN.match(line):
        return Action("open", kind=match.group(1), id=match.group(2), title=match.group(3))
    if match := _TABLE.match(line):
        name = match.group(1).strip()
        return Action("open", kind="table", id=name, title=name)
    if match := _SPOKEN.match(line):
        return Action(match.group(1), text=match.group(2).strip())
    return None


def admit(action: Action | None, allowed_ids: dict[str, set[str]]) -> Action | None:
    """Return the action when it is in the grammar and names a listed asset."""
    if action is None:
        return None
    if action.verb == "go":
        return action if action.place in PLACES else None
    if action.verb == "open":
        if action.kind not in {"dashboard", "notebook", "agent", "table"}:
            return None
        if action.id not in allowed_ids.get(action.kind, set()):
            return None
        return action
    if action.verb in {"ask", "say", "done"} and action.text:
        return action
    return None
