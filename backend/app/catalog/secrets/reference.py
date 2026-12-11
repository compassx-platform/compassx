"""Parse catalog.schema.name and {{secrets/catalog.schema.name}}."""
from __future__ import annotations

import re

from app.catalog.secrets.errors import CatalogSecretError

_NAME = r"[A-Za-z_][A-Za-z0-9_]{0,254}"
_BARE = re.compile(rf"^({_NAME})\.({_NAME})\.({_NAME})$")
_BRACED = re.compile(rf"^\{{\{{secrets/({_NAME})\.({_NAME})\.({_NAME})\}}\}}$")
_EMBEDDED = re.compile(rf"\{{\{{secrets/({_NAME})\.({_NAME})\.({_NAME})\}}\}}")
_MAX_VALUE_BYTES = 65536
EXPECTED = "Expected catalog.schema.secret"


def parse_secret_reference(raw: str) -> tuple[str, str, str]:
    """Return (catalog, schema, name) for a bare or braced reference."""
    text = (raw or "").strip()
    match = _BRACED.match(text) or _BARE.match(text)
    if match is None:
        raise CatalogSecretError(EXPECTED, status_code=400)
    return match.group(1), match.group(2), match.group(3)


def is_secret_reference(raw: str) -> bool:
    try:
        parse_secret_reference(raw)
    except CatalogSecretError:
        return False
    return True


def full_name(catalog: str, schema: str, name: str) -> str:
    return f"{catalog}.{schema}.{name}"


def validate_secret_name(name: str) -> str:
    text = (name or "").strip()
    if _BARE.match(f"main.default.{text}") is None or "." in text or "/" in text:
        raise CatalogSecretError(EXPECTED, status_code=400)
    return text


def validate_secret_value(value: str) -> str:
    if value is None or not str(value).strip():
        raise CatalogSecretError("Secret value is required.", status_code=400)
    if len(value.encode("utf-8")) > _MAX_VALUE_BYTES:
        raise CatalogSecretError(
            "Secret value must be at most 65536 bytes.",
            status_code=400,
        )
    return value


def embedded_secret_names(text: str) -> list[str]:
    """Names inside {{secrets/catalog.schema.name}} markers.

    A marker that starts with {{secrets/ and does not match the three-part
    form is rejected. Plain text is left alone.
    """
    if "{{secrets/" not in (text or ""):
        return []
    found = list(_EMBEDDED.finditer(text))
    if text.count("{{secrets/") != len(found):
        raise CatalogSecretError(EXPECTED, status_code=400)
    return [full_name(match.group(1), match.group(2), match.group(3)) for match in found]


def normalize_mapping(mapping: dict | None) -> tuple[dict, list[str]]:
    """Rewrite whole-value references to the braced form and collect names."""
    if not mapping:
        return {}, []
    rewritten: dict = {}
    names: list[str] = []
    for key, value in mapping.items():
        if not isinstance(value, str):
            rewritten[key] = value
            continue
        embedded = embedded_secret_names(value)
        if embedded:
            names.extend(embedded)
            rewritten[key] = value
            continue
        text = value.strip()
        if is_secret_reference(text):
            catalog, schema, name = parse_secret_reference(text)
            secret_name = full_name(catalog, schema, name)
            names.append(secret_name)
            rewritten[key] = "{{secrets/" + secret_name + "}}"
            continue
        rewritten[key] = value
    return rewritten, names
