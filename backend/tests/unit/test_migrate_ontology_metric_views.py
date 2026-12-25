from types import SimpleNamespace

from app.catalog.metric_views.migrate import ontology_row_to_yaml
from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml


def test_ontology_row_becomes_catalog_yaml():
    row = SimpleNamespace(
        source_catalog="sales",
        source_schema="public",
        source_table="orders",
        description="Orders KPIs",
        joins=[],
        filters=None,
        dimensions=[{"name": "status", "expr": "o_orderstatus"}],
        measures=[{"name": "order_count", "expr": "COUNT(*)"}],
        materialization_dimensions=["status"],
        refresh_interval_minutes=60,
    )
    yaml_text = ontology_row_to_yaml(row)
    assert "source: sales.public.orders" in yaml_text
    assert "fields:" in yaml_text
    doc = parse_metric_view_yaml(yaml_text)
    assert doc.fields[0].name == "status"
