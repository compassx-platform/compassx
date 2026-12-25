"""Generate MEASURE() SQL for metric-view dashboard datasets."""

from __future__ import annotations

from typing import Any


def metric_dataset_sql(dataset: dict[str, Any]) -> str:
    catalog = dataset["catalog"]
    schema = dataset["schema"]
    name = dataset["name"]
    fields = list(dataset.get("fields") or [])
    measures = list(dataset.get("measures") or [])
    select_parts = list(fields) + [f"MEASURE({measure})" for measure in measures]
    if not select_parts:
        select_parts = ["MEASURE(count)"]
    sql = (
        f"SELECT {', '.join(select_parts)} "
        f"FROM {catalog}.{schema}.{name}"
    )
    filters = dataset.get("filters") or []
    if filters:
        sql += " WHERE " + " AND ".join(str(item) for item in filters)
    sql += " GROUP BY ALL"
    return sql


def dataset_sql(dataset: dict[str, Any]) -> str:
    if (dataset.get("kind") or "sql") == "metric_view":
        return metric_dataset_sql(dataset)
    return (dataset.get("sql") or "").strip()
