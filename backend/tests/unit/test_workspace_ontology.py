"""Unit tests for workspace-scoped ontology context tables."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import AccountBase as Base
from app.ontology.context.models import (
    OntologyCertification,
    OntologyDomain,
    OntologyDomainAsset,
    OntologyFeedback,
    OntologyGrant,
    OntologyMetricView,
    OntologyPage,
    OntologyPageAsset,
)

CONTEXT_TABLES = [
    OntologyDomain.__table__,
    OntologyDomainAsset.__table__,
    OntologyPage.__table__,
    OntologyPageAsset.__table__,
    OntologyGrant.__table__,
    OntologyCertification.__table__,
    OntologyMetricView.__table__,
    OntologyFeedback.__table__,
]


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine, tables=CONTEXT_TABLES)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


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


def test_general_domain_is_created_once(db):
    from app.ontology.context.domains import DomainError, ensure_general, rename_domain

    first = ensure_general(db, "ws")
    second = ensure_general(db, "ws")
    assert first.id == second.id
    assert first.name == "General"
    assert first.is_general is True
    assert first.status == "published"
    assert first.depth == 1
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        rename_domain(db, first, "Finance")


def test_sibling_names_ignore_case(db):
    from app.ontology.context.domains import DomainError, create_domain

    parent = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    create_domain(db, "ws", name="Tax", parent_id=parent.id, actor="u")
    with pytest.raises(DomainError, match="A domain with this name already exists here."):
        create_domain(db, "ws", name="tax", parent_id=parent.id, actor="u")


def test_same_name_under_different_parents(db):
    from app.ontology.context.domains import create_domain

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    sales = create_domain(db, "ws", name="Sales", parent_id=None, actor="u")
    create_domain(db, "ws", name="Tax", parent_id=finance.id, actor="u")
    other = create_domain(db, "ws", name="Tax", parent_id=sales.id, actor="u")
    assert other.name == "Tax"


def test_sixth_level_is_rejected(db):
    from app.ontology.context.domains import DomainError, create_domain

    parent_id = None
    for name in ("A", "B", "C", "D", "E"):
        parent_id = create_domain(db, "ws", name=name, parent_id=parent_id, actor="u").id
    with pytest.raises(DomainError, match="A domain can be nested five levels deep."):
        create_domain(db, "ws", name="F", parent_id=parent_id, actor="u")


def test_general_cannot_have_a_child(db):
    from app.ontology.context.domains import DomainError, create_domain, ensure_general

    general = ensure_general(db, "ws")
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        create_domain(db, "ws", name="Tax", parent_id=general.id, actor="u")


def test_general_set_draft_and_delete_raise(db):
    from app.ontology.context.domains import DomainError, delete_domain, ensure_general, set_draft

    general = ensure_general(db, "ws")
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        set_draft(db, general)
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        delete_domain(db, general)


def test_delete_domain_cascades_subdomains(db):
    from app.ontology.context.domains import create_domain, delete_domain

    parent = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    child = create_domain(db, "ws", name="Tax", parent_id=parent.id, actor="u")
    child_id = child.id
    delete_domain(db, parent)
    assert db.get(OntologyDomain, child_id) is None


def test_list_domain_assets_includes_child_not_grandchild(db):
    from app.ontology.context.domains import create_domain, list_domain_assets

    root = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    child = create_domain(db, "ws", name="Tax", parent_id=root.id, actor="u")
    grandchild = create_domain(db, "ws", name="VAT", parent_id=child.id, actor="u")

    root_asset = OntologyDomainAsset(
        workspace_id="ws", domain_id=root.id, asset_kind="table", asset_id="a-root"
    )
    child_asset = OntologyDomainAsset(
        workspace_id="ws", domain_id=child.id, asset_kind="table", asset_id="a-child"
    )
    grand_asset = OntologyDomainAsset(
        workspace_id="ws", domain_id=grandchild.id, asset_kind="table", asset_id="a-grand"
    )
    db.add_all([root_asset, child_asset, grand_asset])
    db.flush()

    assets = list_domain_assets(db, root)
    asset_ids = {row.asset_id for row in assets}
    assert asset_ids == {"a-root", "a-child"}
    assert "a-grand" not in asset_ids


def test_invalid_domain_name_pattern(db):
    from app.ontology.context.domains import DomainError, create_domain

    with pytest.raises(DomainError, match="Choose a domain name that starts with a letter."):
        create_domain(db, "ws", name="9bad", parent_id=None, actor="u")