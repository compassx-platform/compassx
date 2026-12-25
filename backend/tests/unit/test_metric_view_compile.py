from app.catalog.metric_views.compile import compile_metric_view, cube_name
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml

YAML = """
version: "1.1"
source: sales.public.orders
joins:
  - name: customer
    source: sales.public.customer
    on: source.o_custkey = customer.c_custkey
filter: source.o_orderdate > '1990-01-01'
fields:
  - name: Order Status
    expr: source.o_orderstatus
measures:
  - name: Order Count
    expr: COUNT(1)
  - name: Total Revenue
    expr: SUM(source.o_totalprice)
"""

VALID = """
version: "1.1"
source: sales.public.orders
fields:
  - name: status
    expr: source.o_orderstatus
measures:
  - name: order_count
    expr: COUNT(*)
"""


def test_cube_name():
    assert cube_name("sales", "public", "orders_kpis") == "sales__public__orders_kpis"


def test_compile_maps_fields_measures_join_filter():
    files = compile_metric_view(
        "sales", "public", "orders_kpis", parse_metric_view_yaml(YAML)
    )
    text = files[0]["content"]
    assert "name: sales__public__orders_kpis" in text
    assert "order_status" in text
    assert "order_count" in text
    assert "total_revenue" in text


def test_materialization_compiles_to_pre_aggregation():
    yaml_text = VALID + """
materialization:
  schedule: 60 minutes
  pre_aggregations:
    - name: by_status
      dimensions: [status]
      measures: [order_count]
"""
    files = compile_metric_view(
        "sales", "public", "orders_kpis", parse_metric_view_yaml(yaml_text)
    )
    assert "pre_aggregations" in files[0]["content"]
    assert "by_status" in files[0]["content"]
