from app.dashboards.metric_dataset import metric_dataset_sql


def test_metric_dataset_sql():
    sql = metric_dataset_sql({
        "kind": "metric_view",
        "catalog": "sales",
        "schema": "public",
        "name": "orders_kpis",
        "fields": ["status"],
        "measures": ["order_count"],
    })
    assert "MEASURE(order_count)" in sql
    assert "FROM sales.public.orders_kpis" in sql
    assert "GROUP BY ALL" in sql
