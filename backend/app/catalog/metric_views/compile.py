"""Compile metric view YAML into Cube model files."""

from __future__ import annotations

import re
from typing import Any

import yaml
from sqlglot import exp, parse_one

from app.catalog.metric_views.errors import WINDOW_MESSAGE, MetricViewYamlError
from app.catalog.metric_views.yaml_validate import MetricViewDocument, MeasureDef

_NON_MEMBER = re.compile(r"[^A-Za-z0-9_]+")


def cube_name(catalog: str, schema: str, name: str) -> str:
    return f"{catalog}__{schema}__{name}"


def member_name(label: str) -> str:
    slug = _NON_MEMBER.sub("_", label.strip()).strip("_").lower()
    if not slug:
        slug = "member"
    if slug[0].isdigit():
        slug = f"m_{slug}"
    return slug


def compile_metric_view(
    catalog: str, schema: str, name: str, doc: MetricViewDocument
) -> list[dict[str, str]]:
    files: list[dict[str, str]] = []
    cube: dict[str, Any] = {"name": cube_name(catalog, schema, name)}
    if doc.source_sql:
        cube["sql"] = doc.source_sql
    elif doc.source_table:
        cube["sql_table"] = ".".join(doc.source_table)
    else:
        raise MetricViewYamlError("A metric view source must be a table or a SELECT.")

    if doc.comment:
        cube["description"] = doc.comment

    if doc.joins:
        cube["joins"] = []
        for join in doc.joins:
            join_cube = f"{cube['name']}__{member_name(join.name)}"
            files.append({
                "fileName": f"{join_cube}.yml",
                "content": yaml.safe_dump({
                    "cubes": [{
                        "name": join_cube,
                        "sql_table": join.source,
                    }]
                }, sort_keys=False),
            })
            cube["joins"].append({
                "name": join_cube,
                "sql": join.on.replace(f"{join.name}.", f"{join_cube}.").replace("source.", f"{cube['name']}."),
                "relationship": "many_to_one",
            })

    dimensions = []
    for item in doc.fields:
        dim: dict[str, Any] = {
            "name": member_name(item.name),
            "sql": item.expr,
            "type": _dimension_type(item.expr),
            "title": item.display_name or item.name,
        }
        if item.comment:
            dim["description"] = item.comment
        dimensions.append(dim)
    if dimensions:
        cube["dimensions"] = dimensions

    measures = []
    for item in doc.measures:
        measures.append(_compile_measure(item))
    if measures:
        cube["measures"] = measures

    if doc.filter:
        cube["sql"] = _filtered_sql(cube, doc.filter)

    if doc.parameters:
        cube.setdefault("meta", {})["parameters"] = doc.parameters

    if doc.materialization:
        cube["pre_aggregations"] = _compile_pre_aggregations(doc)

    content = yaml.safe_dump({"cubes": [cube]}, sort_keys=False)
    files.insert(0, {"fileName": f"{cube['name']}.yml", "content": content})
    return files


def rewrite_sql_members(sql: str, doc: MetricViewDocument) -> str:
    """Replace YAML field/measure labels with Cube member names."""
    replacements: list[tuple[str, str]] = []
    for item in doc.fields:
        replacements.append((item.name, member_name(item.name)))
    for item in doc.measures:
        replacements.append((item.name, member_name(item.name)))
    replacements.sort(key=lambda pair: len(pair[0]), reverse=True)
    out = sql
    for label, member in replacements:
        if label == member:
            continue
        out = out.replace(f"`{label}`", member)
        out = out.replace(f'"{label}"', member)
        out = re.sub(rf"\bMEASURE\(\s*{re.escape(label)}\s*\)", f"MEASURE({member})", out)
    return out


def _dimension_type(expr: str) -> str:
    lowered = expr.lower()
    if "date" in lowered or "time" in lowered:
        return "time"
    return "string"


def _compile_measure(item: MeasureDef) -> dict[str, Any]:
    if item.window:
        mapped = _compile_window(item)
        if mapped is None:
            raise MetricViewYamlError(WINDOW_MESSAGE)
        return mapped
    kind, sql = _measure_kind(item.expr)
    measure: dict[str, Any] = {
        "name": member_name(item.name),
        "type": kind,
        "title": item.display_name or item.name,
    }
    if sql is not None:
        measure["sql"] = sql
    if item.comment:
        measure["description"] = item.comment
    return measure


def _measure_kind(expr: str) -> tuple[str, str | None]:
    tree = parse_one(expr, read="duckdb")
    if isinstance(tree, exp.Alias):
        tree = tree.this
    if isinstance(tree, exp.Count):
        if tree.args.get("distinct") or isinstance(tree.this, exp.Distinct):
            inner = tree.this
            if isinstance(inner, exp.Distinct):
                arg = inner.expressions[0] if inner.expressions else inner.this
            else:
                arg = tree.this
            return "count_distinct", arg.sql(dialect="duckdb") if arg is not None else None
        return "count", None
    mapping = {
        exp.Sum: "sum",
        exp.Avg: "avg",
        exp.Min: "min",
        exp.Max: "max",
    }
    for cls, kind in mapping.items():
        if isinstance(tree, cls):
            inner = tree.this
            return kind, inner.sql(dialect="duckdb") if inner is not None else None
    # composed
    return "number", expr


def _compile_window(item: MeasureDef) -> dict[str, Any] | None:
    window = item.window or {}
    order = window.get("order")
    if not order:
        return None
    kind, sql = _measure_kind(item.expr)
    measure: dict[str, Any] = {
        "name": member_name(item.name),
        "type": kind if kind != "number" else "sum",
        "title": item.display_name or item.name,
        "rolling_window": {
            "trailing": window.get("range") or window.get("trailing") or "unbounded",
            "offset": window.get("offset") or "end",
        },
    }
    if sql:
        measure["sql"] = sql
    return measure


def _filtered_sql(cube: dict[str, Any], filt: str) -> str:
    if cube.get("sql"):
        return f"SELECT * FROM ({cube['sql']}) AS source WHERE {filt}"
    table = cube.get("sql_table")
    cube.pop("sql_table", None)
    return f"SELECT * FROM {table} AS source WHERE {filt}"


def _compile_pre_aggregations(doc: MetricViewDocument) -> list[dict[str, Any]]:
    materialization = doc.materialization or {}
    items = materialization.get("pre_aggregations") or materialization.get("materialized_views") or []
    out = []
    for item in items:
        if not isinstance(item, dict):
            continue
        out.append({
            "name": member_name(str(item.get("name") or "rollup")),
            "measures": [member_name(str(m)) for m in (item.get("measures") or [])],
            "dimensions": [member_name(str(d)) for d in (item.get("dimensions") or [])],
        })
    return out
