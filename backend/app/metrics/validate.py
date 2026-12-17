"""SQL validation for metric view measures, dimensions, and filters."""

from __future__ import annotations

from sqlglot import exp, parse_one

MEASURE_MESSAGE = (
    "A measure must be SUM, COUNT, AVG, MIN, MAX, or COUNT DISTINCT."
)
SCALAR_MESSAGE = "A dimension expression must be scalar."
EXPRESSION_MESSAGE = "That expression is not allowed on a metric view."

_ALLOWED_MEASURE_NAMES = frozenset({"SUM", "COUNT", "AVG", "MIN", "MAX"})
_FORBIDDEN_NODES = (
    exp.Subquery,
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Command,
)


class MetricError(Exception):
    """Raised when metric view SQL or configuration is invalid."""


def _reject_forbidden(tree: exp.Expression, *, message: str = EXPRESSION_MESSAGE) -> None:
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise MetricError(message)


def _reject_semicolon(expr: str, *, message: str = EXPRESSION_MESSAGE) -> None:
    if ";" in expr:
        raise MetricError(message)


def validate_measure(expr: str) -> dict[str, str]:
    _reject_semicolon(expr, message=MEASURE_MESSAGE)
    try:
        root = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricError(MEASURE_MESSAGE) from exc
    _reject_forbidden(root, message=MEASURE_MESSAGE)
    if isinstance(root, exp.AggFunc):
        kind = _agg_measure_kind(root)
        if kind is not None:
            return {"kind": kind, "expr": expr}
    if isinstance(root, exp.Anonymous):
        name = (root.name or "").upper()
        if name in _ALLOWED_MEASURE_NAMES:
            kind = name.lower()
            if name == "COUNT" and root.args.get("distinct"):
                kind = "count_distinct"
            return {"kind": kind, "expr": expr}
    raise MetricError(MEASURE_MESSAGE)


def _agg_measure_kind(node: exp.AggFunc) -> str | None:
    if isinstance(node, exp.Count):
        this = node.args.get("this")
        if isinstance(this, exp.Distinct):
            return "count_distinct"
        return "count"
    key = node.key
    if key in ("sum", "avg", "min", "max"):
        return key
    name = (node.sql_name() or "").upper()
    if name == "COUNT":
        return "count"
    if name in _ALLOWED_MEASURE_NAMES:
        return name.lower()
    return None


def validate_dimension(expr: str) -> None:
    _reject_semicolon(expr, message=SCALAR_MESSAGE)
    try:
        root = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricError(SCALAR_MESSAGE) from exc
    _reject_forbidden(root, message=SCALAR_MESSAGE)
    for node in root.walk():
        if isinstance(node, exp.AggFunc):
            raise MetricError(SCALAR_MESSAGE)
        if isinstance(node, exp.Anonymous):
            name = (node.name or "").upper()
            if name in _ALLOWED_MEASURE_NAMES:
                raise MetricError(SCALAR_MESSAGE)


def validate_expression(expr: str) -> None:
    if not expr or not expr.strip():
        return
    _reject_semicolon(expr)
    try:
        root = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricError(EXPRESSION_MESSAGE) from exc
    _reject_forbidden(root)