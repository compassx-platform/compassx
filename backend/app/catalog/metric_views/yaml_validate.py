"""Parse and validate Databricks-style metric view YAML."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import yaml
from sqlglot import exp, parse_one

from app.catalog.metric_views.errors import (
    EXPRESSION_MESSAGE,
    MEASURE_MESSAGE,
    SCALAR_MESSAGE,
    SOURCE_MESSAGE,
    VERSION_MESSAGE,
    WINDOW_MESSAGE,
    MetricViewYamlError,
)

_TABLE = re.compile(
    r"^([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z][A-Za-z0-9_]*)$"
)
_FORBIDDEN = (
    exp.Subquery,
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Command,
)


@dataclass
class FieldDef:
    name: str
    expr: str
    comment: str | None = None
    display_name: str | None = None
    synonyms: list[str] = field(default_factory=list)
    format: str | None = None


@dataclass
class MeasureDef:
    name: str
    expr: str
    comment: str | None = None
    display_name: str | None = None
    synonyms: list[str] = field(default_factory=list)
    format: str | None = None
    window: dict[str, Any] | None = None


@dataclass
class JoinDef:
    name: str
    source: str
    on: str


@dataclass
class MetricViewDocument:
    version: str
    comment: str | None
    source_table: tuple[str, str, str] | None
    source_sql: str | None
    joins: list[JoinDef]
    filter: str | None
    fields: list[FieldDef]
    measures: list[MeasureDef]
    parameters: list[dict[str, Any]]
    materialization: dict[str, Any] | None


def parse_metric_view_yaml(text: str) -> MetricViewDocument:
    try:
        raw = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise MetricViewYamlError("Metric view YAML is invalid.") from exc
    if not isinstance(raw, dict):
        raise MetricViewYamlError("Metric view YAML is invalid.")

    version = str(raw.get("version") or "")
    if version != "1.1":
        raise MetricViewYamlError(VERSION_MESSAGE)

    source_table, source_sql = _parse_source(raw.get("source"))
    fields_raw = raw.get("fields")
    if fields_raw is None:
        fields_raw = raw.get("dimensions") or []
    measures_raw = raw.get("measures") or []
    if not fields_raw and not measures_raw:
        raise MetricViewYamlError("A metric view needs fields or measures.")

    fields = [_parse_field(item) for item in fields_raw]
    measures = [_parse_measure(item) for item in measures_raw]
    joins = [_parse_join(item) for item in (raw.get("joins") or [])]
    filt = raw.get("filter")
    if filt:
        _validate_scalar(str(filt), EXPRESSION_MESSAGE)

    parameters = raw.get("parameters") or []
    if parameters and not isinstance(parameters, list):
        raise MetricViewYamlError(EXPRESSION_MESSAGE)

    materialization = raw.get("materialization")
    if materialization is not None and not isinstance(materialization, dict):
        raise MetricViewYamlError(EXPRESSION_MESSAGE)

    return MetricViewDocument(
        version=version,
        comment=raw.get("comment"),
        source_table=source_table,
        source_sql=source_sql,
        joins=joins,
        filter=str(filt) if filt else None,
        fields=fields,
        measures=measures,
        parameters=list(parameters),
        materialization=materialization,
    )


def source_tables(doc: MetricViewDocument) -> list[tuple[str, str, str]]:
    tables: list[tuple[str, str, str]] = []
    if doc.source_table:
        tables.append(doc.source_table)
    if doc.source_sql:
        tables.extend(_tables_in_sql(doc.source_sql))
    for join in doc.joins:
        parsed = _TABLE.match(join.source)
        if not parsed:
            raise MetricViewYamlError(SOURCE_MESSAGE)
        tables.append((parsed.group(1), parsed.group(2), parsed.group(3)))
    # unique preserve order
    seen: set[tuple[str, str, str]] = set()
    out: list[tuple[str, str, str]] = []
    for item in tables:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _parse_source(source: Any) -> tuple[tuple[str, str, str] | None, str | None]:
    if not isinstance(source, str) or not source.strip():
        raise MetricViewYamlError(SOURCE_MESSAGE)
    text = source.strip()
    match = _TABLE.match(text)
    if match:
        return (match.group(1), match.group(2), match.group(3)), None
    if text.lower().startswith("select"):
        if "measure(" in text.lower():
            raise MetricViewYamlError(SOURCE_MESSAGE)
        try:
            tree = parse_one(text, read="duckdb")
        except Exception as exc:
            raise MetricViewYamlError(SOURCE_MESSAGE) from exc
        if not isinstance(tree, exp.Select):
            raise MetricViewYamlError(SOURCE_MESSAGE)
        return None, text
    raise MetricViewYamlError(SOURCE_MESSAGE)


def _parse_field(item: Any) -> FieldDef:
    if not isinstance(item, dict) or not item.get("name") or not item.get("expr"):
        raise MetricViewYamlError(SCALAR_MESSAGE)
    expr = str(item["expr"])
    _validate_scalar(expr, SCALAR_MESSAGE)
    return FieldDef(
        name=str(item["name"]),
        expr=expr,
        comment=item.get("comment"),
        display_name=item.get("display_name"),
        synonyms=list(item.get("synonyms") or []),
        format=item.get("format"),
    )


def _parse_measure(item: Any) -> MeasureDef:
    if not isinstance(item, dict) or not item.get("name") or not item.get("expr"):
        raise MetricViewYamlError(MEASURE_MESSAGE)
    expr = str(item["expr"])
    _validate_measure(expr)
    window = item.get("window")
    if window is not None and not isinstance(window, dict):
        raise MetricViewYamlError(WINDOW_MESSAGE)
    return MeasureDef(
        name=str(item["name"]),
        expr=expr,
        comment=item.get("comment"),
        display_name=item.get("display_name"),
        synonyms=list(item.get("synonyms") or []),
        format=item.get("format"),
        window=window,
    )


def _parse_join(item: Any) -> JoinDef:
    if not isinstance(item, dict) or not item.get("name") or not item.get("source"):
        raise MetricViewYamlError(EXPRESSION_MESSAGE)
    on_sql = item.get("on")
    if on_sql is None:
        on_sql = item.get(True)
    if not on_sql:
        raise MetricViewYamlError(EXPRESSION_MESSAGE)
    _validate_scalar(str(on_sql), EXPRESSION_MESSAGE)
    return JoinDef(name=str(item["name"]), source=str(item["source"]), on=str(on_sql))


def _validate_scalar(expr: str, message: str) -> None:
    if ";" in expr:
        raise MetricViewYamlError(message)
    try:
        tree = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricViewYamlError(message) from exc
    if isinstance(tree, (exp.Select, exp.Union, exp.With)):
        raise MetricViewYamlError(message)
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise MetricViewYamlError(message)


def _validate_measure(expr: str) -> None:
    if ";" in expr:
        raise MetricViewYamlError(MEASURE_MESSAGE)
    try:
        tree = parse_one(expr, read="duckdb")
    except Exception as exc:
        raise MetricViewYamlError(MEASURE_MESSAGE) from exc
    if isinstance(tree, (exp.Select, exp.Union, exp.With)):
        raise MetricViewYamlError(MEASURE_MESSAGE)
    for node in tree.walk():
        if isinstance(node, _FORBIDDEN):
            raise MetricViewYamlError(MEASURE_MESSAGE)
    if not _contains_aggregate(tree):
        raise MetricViewYamlError(MEASURE_MESSAGE)


def _contains_aggregate(tree: exp.Expression) -> bool:
    for node in tree.walk():
        if isinstance(node, exp.AggFunc):
            return True
        if isinstance(node, exp.Anonymous) and (node.name or "").upper() in {
            "SUM", "COUNT", "AVG", "MIN", "MAX", "MEASURE",
        }:
            return True
    return False


def _tables_in_sql(sql: str) -> list[tuple[str, str, str]]:
    tree = parse_one(sql, read="duckdb")
    found: list[tuple[str, str, str]] = []
    for table in tree.find_all(exp.Table):
        catalog = table.catalog
        schema = table.db
        name = table.name
        if catalog and schema and name:
            found.append((catalog, schema, name))
    return found
