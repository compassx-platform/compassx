from app.sql_warehouse.cube_client import _normalize_cube_result, _parse_cubesql_body


def test_parse_ndjson_schema_and_array_rows():
    body = _parse_cubesql_body(
        '{"schema":[{"name":"status"},{"name":"order_count"}]}\n'
        '{"data":[["Fulfilled", 3]]}\n'
    )
    result = _normalize_cube_result(body)
    assert result["columns"] == ["status", "order_count"]
    assert result["rows"] == [["Fulfilled", 3]]
