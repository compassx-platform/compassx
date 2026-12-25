import pytest

from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml
from app.catalog.metric_views.errors import MetricViewYamlError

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


def test_parse_valid_yaml():
    doc = parse_metric_view_yaml(VALID)
    assert doc.source_table == ("sales", "public", "orders")
    assert doc.fields[0].name == "status"
    assert doc.measures[0].name == "order_count"


def test_reject_subquery_in_field():
    bad = VALID.replace("source.o_orderstatus", "(SELECT 1)")
    with pytest.raises(MetricViewYamlError, match="scalar"):
        parse_metric_view_yaml(bad)


def test_reject_missing_version():
    with pytest.raises(MetricViewYamlError, match="version"):
        parse_metric_view_yaml(
            "source: sales.public.orders\nfields:\n  - name: a\n    expr: a\n"
        )


def test_dimensions_synonym():
    text = VALID.replace("fields:", "dimensions:")
    doc = parse_metric_view_yaml(text)
    assert doc.fields[0].name == "status"
