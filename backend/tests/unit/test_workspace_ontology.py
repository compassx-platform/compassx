"""Unit tests for workspace-scoped ontology context tables."""


def test_context_tables_exist():
    from app.ontology.context.models import OntologyDomain, OntologyPage, OntologyMetricView

    assert OntologyDomain.__tablename__ == "ontology_domains"
    assert OntologyPage.__tablename__ == "ontology_pages"
    assert OntologyMetricView.__tablename__ == "ontology_metric_views"