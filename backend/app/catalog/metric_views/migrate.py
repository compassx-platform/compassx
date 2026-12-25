"""Convert ontology metric view rows into catalog YAML."""

from __future__ import annotations

from typing import Any


def _get(row: Any, key: str, default: Any = None) -> Any:
    if isinstance(row, dict):
        return row.get(key, default)
    try:
        return row[key]
    except Exception:
        return getattr(row, key, default)


def ontology_row_to_yaml(row: Any) -> str:
    source = f"{_get(row, 'source_catalog')}.{_get(row, 'source_schema')}.{_get(row, 'source_table')}"
    lines = ['version: "1.1"', f"source: {source}"]
    description = _get(row, "description")
    if description:
        lines.append(f"comment: {description!r}")
    joins = _get(row, "joins") or []
    if joins:
        lines.append("joins:")
        for join in joins:
            alias = join.get("alias") or join.get("table")
            table = f"{join.get('catalog')}.{join.get('schema')}.{join.get('table')}"
            lines.append(f"  - name: {alias}")
            lines.append(f"    source: {table}")
            lines.append(f"    'on': {join.get('on_sql')}")
    filters = _get(row, "filters")
    if filters:
        lines.append(f"filter: {filters}")
    lines.append("fields:")
    for dim in _get(row, "dimensions") or []:
        lines.append(f"  - name: {dim.get('name')}")
        lines.append(f"    expr: {dim.get('expr')}")
    lines.append("measures:")
    measures = _get(row, "measures") or []
    for measure in measures:
        lines.append(f"  - name: {measure.get('name')}")
        lines.append(f"    expr: {measure.get('expr')}")
    grain = _get(row, "materialization_dimensions") or []
    if grain:
        lines.append("materialization:")
        lines.append(f"  schedule: {_get(row, 'refresh_interval_minutes', 60)} minutes")
        lines.append("  pre_aggregations:")
        lines.append("    - name: grain")
        lines.append(f"      dimensions: [{', '.join(grain)}]")
        measure_names = [m.get("name") for m in measures if m.get("name")]
        lines.append(f"      measures: [{', '.join(measure_names)}]")
    return "\n".join(lines) + "\n"
