"""Unit tests for workspace-scoped ontology context tables."""


def test_context_tables_exist():
    from app.ontology.context.models import OntologyDomain, OntologyGrant, OntologyPage, OntologyMetricView

    assert OntologyDomain.__tablename__ == "ontology_domains"
    assert OntologyPage.__tablename__ == "ontology_pages"
    assert OntologyMetricView.__tablename__ == "ontology_metric_views"

    domain_index_names = {index.name for index in OntologyDomain.__table__.indexes}
    assert domain_index_names == {
        "uq_ontology_domain_sibling_child",
        "uq_ontology_domain_sibling_root",
        "ix_ontology_domains_parent_id",
    }

    grant_index_names = {index.name for index in OntologyGrant.__table__.indexes}
    assert grant_index_names == {
        "uq_ontology_grant_domain",
        "uq_ontology_grant_workspace",
    }