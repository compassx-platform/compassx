from app.sql_warehouse.query.metric_gate import (
    STAR_MESSAGE,
    MetricGateError,
    gate_sql,
    prepare_cube_sql,
)
import pytest

YAML = """
version: "1.1"
source: sales.public.orders
fields:
  - name: status
    expr: source.o_orderstatus
measures:
  - name: order_count
    expr: COUNT(*)
"""


def test_non_metric_sql_unchanged():
    sql = "SELECT 1"
    assert gate_sql(
        engine="duckdb",
        sql=sql,
        metric_views=set(),
        catalog="c",
        schema="s",
        workspace_id="w",
    ) == sql


def test_prepare_cube_sql_rewrites_name_and_group_by_all():
    sql = (
        "SELECT status, MEASURE(order_count) "
        "FROM sales.public.orders_kpis GROUP BY ALL"
    )
    out = prepare_cube_sql(
        sql,
        catalog="sales",
        schema="public",
        view_ref=("sales", "public", "orders_kpis"),
        yaml_definition=YAML,
    )
    assert "sales__public__orders_kpis" in out
    assert "GROUP BY ALL" not in out.upper()
    assert "MEASURE(order_count)" in out


def test_prepare_cube_sql_rejects_select_star():
    with pytest.raises(MetricGateError, match="SELECT \\*"):
        prepare_cube_sql(
            "SELECT * FROM sales.public.orders_kpis",
            catalog="sales",
            schema="public",
            view_ref=("sales", "public", "orders_kpis"),
            yaml_definition=YAML,
        )
    assert STAR_MESSAGE
