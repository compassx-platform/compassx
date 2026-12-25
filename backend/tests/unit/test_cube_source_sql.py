import pytest

from app.catalog.metric_views.errors import INNER_SQL_MESSAGE
from app.sql_warehouse.internal_cube import reject_metric_source_sql
from app.sql_warehouse.query.metric_gate import MetricGateError


def test_inner_sql_cannot_use_measure():
    with pytest.raises(MetricGateError, match="metric view"):
        reject_metric_source_sql("SELECT MEASURE(x) FROM sales.public.orders_kpis")


def test_inner_sql_allows_table_select():
    reject_metric_source_sql("SELECT o_orderkey FROM sales.public.orders")
