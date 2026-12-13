from __future__ import annotations

import hashlib
from dataclasses import dataclass

from app.catalog.managed_postgres.names import normalize_name

TYPE_MAP = {
    "string": "TEXT",
    "int32": "INTEGER",
    "int64": "BIGINT",
    "float32": "REAL",
    "float64": "DOUBLE PRECISION",
    "bool": "BOOLEAN",
    "date": "DATE",
    "timestamp": "TIMESTAMP WITH TIME ZONE",
    "decimal": "NUMERIC",
    "binary": "BYTEA",
    "json": "JSONB",
}


@dataclass
class ColumnSpec:
    name: str
    data_type: str
    nullable: bool = True
    dimension: int | None = None
    similarity_index: str | None = None


def cosine_index_name(table: str, column: str) -> str:
    full = f"{table}_{column}_cosine"
    if len(full) <= 63:
        return full
    base = f"{table}_{column}"
    digest = hashlib.sha256(base.encode()).hexdigest()[:12]
    return f"{base[:50]}_{digest}"


def _vector_dimension(value) -> int:
    if type(value) is not int or value < 1 or value > 2000:
        raise ValueError("Vector dimension must be an integer from 1 to 2000.")
    return value


def create_table_statements(schema: str, table: str, columns: list[ColumnSpec]) -> list[str]:
    schema_name = normalize_name(schema)
    table_name = normalize_name(table)
    if not columns:
        raise ValueError("A managed table needs at least one column.")
    parts: list[str] = []
    indexes: list[str] = []
    seen: set[str] = set()
    for column in columns:
        column_name = normalize_name(column.name)
        if column_name in seen:
            raise ValueError(f"Duplicate column '{column_name}'.")
        seen.add(column_name)
        data_type = (column.data_type or "").strip().lower()
        if data_type == "vector":
            pg_type = f"vector({_vector_dimension(column.dimension)})"
            index = (column.similarity_index or "").strip().lower()
            if index == "cosine":
                index_name = cosine_index_name(table_name, column_name)
                indexes.append(
                    f'CREATE INDEX "{index_name}" ON "{schema_name}"."{table_name}" '
                    f'USING hnsw ("{column_name}" vector_cosine_ops)'
                )
            elif index:
                raise ValueError("Similarity index must be cosine or empty.")
        elif data_type in TYPE_MAP:
            pg_type = TYPE_MAP[data_type]
        else:
            raise ValueError(f"Unsupported column type '{column.data_type}'.")
        null_sql = "NULL" if column.nullable else "NOT NULL"
        parts.append(f'"{column_name}" {pg_type} {null_sql}')
    create_sql = f'CREATE TABLE "{schema_name}"."{table_name}" (\n  ' + ",\n  ".join(parts) + "\n)"
    return [create_sql, *indexes]
