"""Read-only checks for statements Ask is allowed to run."""

from __future__ import annotations

import sqlglot
from sqlglot import exp
import sqlparse

MAX_STATEMENTS = 6
ROW_CAP = 200

_WRITE = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter, exp.Command)


def split_statements(sql: str) -> list[str]:
    return [part.strip().rstrip(";").strip() for part in sqlparse.split(sql or "") if part.strip()]


def statement_error(sql: str) -> str | None:
    """Return a reason to reject one statement, or None when it may run."""
    parts = split_statements(sql)
    if not parts:
        return "Empty SQL"
    if len(parts) != 1:
        return "Ask runs one statement at a time"
    try:
        expression = sqlglot.parse_one(parts[0], read="duckdb")
    except sqlglot.errors.ParseError:
        return "SQL parsing failed"
    if not isinstance(expression, (exp.Select, exp.Union)):
        return "Only a SELECT statement can run"
    for node in expression.walk():
        if isinstance(node, _WRITE):
            return "Only a SELECT statement can run"
    return None


def accept_statements(statements: list[str]) -> tuple[list[str], str | None]:
    """Keep at most six single read-only statements.

    A bad statement rejects the whole batch before anything runs.
    A seventh statement is dropped.
    """
    cleaned: list[str] = []
    for raw in statements:
        reason = statement_error(raw or "")
        if reason:
            return [], reason
        cleaned.append(split_statements(raw)[0])
        if len(cleaned) == MAX_STATEMENTS:
            break
    if not cleaned:
        return [], "Empty SQL"
    return cleaned, None


def table_names(sql: str) -> list[str]:
    try:
        expression = sqlglot.parse_one(sql, read="duckdb")
    except sqlglot.errors.ParseError:
        return []
    found: list[str] = []
    for table in expression.find_all(exp.Table):
        parts = [part for part in (table.catalog, table.db, table.name) if part]
        if parts:
            found.append(".".join(parts))
    return found
