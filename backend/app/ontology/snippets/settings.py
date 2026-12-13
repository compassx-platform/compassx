"""Account setting for how often learned snippets are rebuilt."""

from __future__ import annotations

DEFAULT_INTERVAL_MINUTES = 60
MIN_INTERVAL_MINUTES = 15
MAX_INTERVAL_MINUTES = 1440


def ontology_interval_error(body: dict) -> str | None:
    """Return an error when a settings patch carries an illegal interval.

    A missing key is valid and means the worker keeps using 60.
    """
    ontology = body.get("ontology")
    if not isinstance(ontology, dict) or "rebuild_interval_minutes" not in ontology:
        return None
    value = ontology["rebuild_interval_minutes"]
    if type(value) is not int or value < MIN_INTERVAL_MINUTES or value > MAX_INTERVAL_MINUTES:
        return "Ontology rebuild interval must be an integer from 15 to 1440 minutes."
    return None


def rebuild_interval_minutes(settings: dict | None) -> int:
    raw = DEFAULT_INTERVAL_MINUTES
    if isinstance(settings, dict):
        ontology = settings.get("ontology")
        if isinstance(ontology, dict) and "rebuild_interval_minutes" in ontology:
            raw = ontology["rebuild_interval_minutes"]
    if type(raw) is not int or raw < MIN_INTERVAL_MINUTES or raw > MAX_INTERVAL_MINUTES:
        return DEFAULT_INTERVAL_MINUTES
    return raw
