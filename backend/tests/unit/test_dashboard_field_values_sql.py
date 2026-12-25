from sqlglot import parse


def test_field_values_wrap_survives_trailing_line_comment():
    sql = "SELECT site_key FROM bluconnect.renewable.solar_daily\n-- cache-buster"
    wrapped = (
        f'SELECT DISTINCT "site_key" FROM (\n{sql}\n) _q '
        'WHERE "site_key" IS NOT NULL ORDER BY 1 LIMIT 1000'
    )
    statements = parse(wrapped, read="duckdb")
    assert statements
    assert statements[0] is not None
