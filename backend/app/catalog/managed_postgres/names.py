from __future__ import annotations

import re

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")


def normalize_name(value: str) -> str:
    name = (value or "").strip().lower()
    if not NAME_RE.match(name):
        raise ValueError(
            "Name must start with a letter and use only letters, digits, and underscore, up to 63 characters."
        )
    return name


def protected_database_names(account_db: str, system_db: str) -> set[str]:
    return {"postgres", (account_db or "").strip().lower(), (system_db or "").strip().lower()}


def assert_database_allowed(name: str, account_db: str, system_db: str) -> None:
    if name in protected_database_names(account_db, system_db):
        raise ValueError(f"Database name '{name}' is reserved.")


def uses_connected_postgres(catalog) -> bool:
    return (
        getattr(catalog, "catalog_type", None) == "postgres"
        and bool(getattr(catalog, "connection_id", None))
        and bool(getattr(catalog, "database_name", None))
    )
