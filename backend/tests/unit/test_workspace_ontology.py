"""Unit tests for workspace-scoped ontology context tables."""

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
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


def test_domain_name_rejects_trailing_newline(db):
    from app.ontology.context.domains import DomainError, create_domain

    with pytest.raises(DomainError, match="Choose a domain name that starts with a letter."):
        create_domain(db, "ws", name="Finance\n", parent_id=None, actor="u")


def test_create_domain_sets_draft_status(db):
    from app.ontology.context.domains import create_domain

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    assert domain.status == "draft"


def test_missing_parent_raises(db):
    from app.ontology.context.domains import DomainError, create_domain

    with pytest.raises(DomainError, match="Choose a domain in this workspace."):
        create_domain(db, "ws", name="Tax", parent_id="missing-parent", actor="u")


def test_parent_in_other_workspace_raises_and_does_not_store_child(db):
    from app.ontology.context.domains import DomainError, create_domain

    other_parent = create_domain(db, "other-ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(DomainError, match="Choose a domain in this workspace."):
        create_domain(db, "ws", name="Tax", parent_id=other_parent.id, actor="u")
    stored = (
        db.execute(
            select(func.count())
            .select_from(OntologyDomain)
            .where(OntologyDomain.workspace_id == "ws", OntologyDomain.name == "Tax")
        ).scalar()
    )
    assert stored == 0


def test_reserved_general_name_on_create_and_rename(db):
    from app.ontology.context.domains import DomainError, create_domain, rename_domain

    with pytest.raises(DomainError, match="The General domain stays as it is."):
        create_domain(db, "ws", name="general", parent_id=None, actor="u")
    parent = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        create_domain(db, "ws", name="GENERAL", parent_id=parent.id, actor="u")
    domain = create_domain(db, "ws", name="Sales", parent_id=None, actor="u")
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        rename_domain(db, domain, "general")


def test_ensure_general_rejects_existing_general_named_root(db):
    from app.ontology.context.domains import DomainError, ensure_general

    db.add(
        OntologyDomain(
            workspace_id="ws",
            parent_id=None,
            name="general",
            is_general=False,
            status="draft",
            depth=1,
            created_by="u",
        )
    )
    db.flush()
    with pytest.raises(DomainError, match="The General domain stays as it is."):
        ensure_general(db, "ws")


def test_list_domain_assets_ignores_child_in_other_workspace(db):
    from app.ontology.context.domains import create_domain, list_domain_assets

    root = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    foreign_child = OntologyDomain(
        workspace_id="other-ws",
        parent_id=root.id,
        name="Tax",
        status="draft",
        depth=2,
        created_by="u",
    )
    db.add(foreign_child)
    db.flush()
    db.add(
        OntologyDomainAsset(
            workspace_id="other-ws",
            domain_id=foreign_child.id,
            asset_kind="table",
            asset_id="foreign-only",
        )
    )
    db.flush()

    asset_ids = {row.asset_id for row in list_domain_assets(db, root)}
    assert "foreign-only" not in asset_ids


def test_sibling_unique_index_raises_integrity_error(db):
    from app.ontology.context.domains import create_domain

    parent = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    db.add(
        OntologyDomain(
            workspace_id="ws",
            parent_id=parent.id,
            name="Tax",
            status="draft",
            depth=2,
            created_by="u",
        )
    )
    db.add(
        OntologyDomain(
            workspace_id="ws",
            parent_id=parent.id,
            name="tax",
            status="draft",
            depth=2,
            created_by="u",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()


def test_workspace_admin_has_every_grant(db):
    from app.ontology.context.grants import has_grant

    assert (
        has_grant(
            db,
            workspace_id="ws",
            user_id="u",
            role="workspace_admin",
            permission="manage_pages",
            domain_id="d",
        )
        is True
    )


def test_domain_grant_does_not_cover_another_domain(db):
    from app.ontology.context.grants import grant, has_grant

    grant(db, "ws", "u", "manage_pages", domain_id="finance")
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", "finance") is True
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", "sales") is False


def test_workspace_grant_covers_every_domain(db):
    from app.ontology.context.grants import grant, has_grant

    grant(db, "ws", "u", "certify", domain_id=None)
    assert has_grant(db, "ws", "u", "analyst", "certify", "finance") is True


def test_analyst_without_grant_lacks_manage_domain(db):
    from app.ontology.context.grants import has_grant

    assert has_grant(db, "ws", "u", "analyst", "manage_domain", "finance") is False


def test_null_requested_domain_requires_workspace_wide_grant(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant, has_grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "u", "manage_pages", domain_id=finance.id)
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", None) is False
    grant(db, "ws", "u", "certify", domain_id=None)
    assert has_grant(db, "ws", "u", "analyst", "certify", None) is True


def test_require_grant_raises_when_denied(db):
    from app.ontology.context.grants import GrantError, require_grant

    with pytest.raises(GrantError, match="You cannot change this domain."):
        require_grant(db, "ws", "u", "analyst", "manage_domain", "finance")


def test_parent_domain_grant_covers_child_not_sibling_branch(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant, has_grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    tax = create_domain(db, "ws", name="Tax", parent_id=finance.id, actor="u")
    sales = create_domain(db, "ws", name="Sales", parent_id=None, actor="u")
    grant(db, "ws", "u", "manage_pages", domain_id=finance.id)
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", tax.id) is True
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", sales.id) is False


def test_unknown_permission_denied_for_admin_and_analyst(db):
    from app.ontology.context.grants import GrantError, has_grant, require_grant

    assert has_grant(db, "ws", "u", "workspace_admin", "drop_all", "d") is False
    assert has_grant(db, "ws", "u", "analyst", "drop_all", "d") is False
    with pytest.raises(GrantError, match="You cannot change this domain."):
        require_grant(db, "ws", "u", "workspace_admin", "drop_all", "d")


def test_grant_on_foreign_domain_id_does_not_match_in_workspace(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant, has_grant

    foreign = create_domain(db, "other-ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "u", "manage_pages", domain_id=foreign.id)
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", foreign.id) is False


def test_duplicate_grant_raises_grant_error(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant, has_grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "u", "manage_pages", domain_id=finance.id)
    with pytest.raises(GrantError, match="You cannot change this domain."):
        grant(db, "ws", "u", "manage_pages", domain_id=finance.id)
    assert db.get(OntologyDomain, finance.id) is not None
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", finance.id) is True


def test_cycle_domain_ancestor_walk_terminates(db):
    from app.ontology.context.grants import grant, has_grant

    cycle_x = "cycle-node-x"
    cycle_y = "cycle-node-y"
    db.add_all(
        [
            OntologyDomain(
                id=cycle_x,
                workspace_id="ws",
                parent_id=cycle_y,
                name="CycleX",
                status="draft",
                depth=1,
                created_by="u",
            ),
            OntologyDomain(
                id=cycle_y,
                workspace_id="ws",
                parent_id=cycle_x,
                name="CycleY",
                status="draft",
                depth=1,
                created_by="u",
            ),
        ]
    )
    db.flush()
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", cycle_x) is False
    grant(db, "ws", "u", "manage_pages", domain_id=cycle_y)
    assert has_grant(db, "ws", "u", "analyst", "manage_pages", cycle_x) is True


def test_member_can_create_page_as_draft(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import create_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body="content",
        synonyms=[],
        actor="member-a",
    )
    assert page.status == "draft"
    assert page.owner_id == "member-a"
    assert page.created_by == "member-a"
    assert page.published_at is None


def test_create_page_body_too_long(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import PageError, create_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(PageError, match="A page body is at most 100000 characters."):
        create_page(
            db,
            "ws",
            domain_id=domain.id,
            title="Revenue",
            description=None,
            body="x" * 100_001,
            synonyms=[],
            actor="u",
        )


def test_create_page_synonym_limits(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import PageError, create_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(PageError, match="A page can have 20 synonyms of 80 characters."):
        create_page(
            db,
            "ws",
            domain_id=domain.id,
            title="Revenue",
            description=None,
            body=None,
            synonyms=[f"s{i}" for i in range(21)],
            actor="u",
        )
    with pytest.raises(PageError, match="A page can have 20 synonyms of 80 characters."):
        create_page(
            db,
            "ws",
            domain_id=domain.id,
            title="Revenue2",
            description=None,
            body=None,
            synonyms=["x" * 81],
            actor="u",
        )


def test_publish_page_without_grant_raises(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError
    from app.ontology.context.pages import create_page, publish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    with pytest.raises(GrantError, match="You cannot change this domain."):
        publish_page(db, page, user_id="other", role="analyst")


def test_publish_page_with_manage_pages_grant(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(db, page, user_id="editor", role="analyst")
    assert page.status == "published"
    assert page.published_at is not None
    assert page.published_at.tzinfo is not None


def test_create_page_returns_existing_published_same_title(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    original = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body="v1",
        synonyms=[],
        actor="u",
    )
    publish_page(db, original, user_id="editor", role="analyst")
    count_before = db.execute(select(func.count()).select_from(OntologyPage)).scalar()
    returned = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="revenue",
        description=None,
        body="v2",
        synonyms=[],
        actor="other",
    )
    count_after = db.execute(select(func.count()).select_from(OntologyPage)).scalar()
    assert returned.id == original.id
    assert returned.title == "Revenue"
    assert count_before == count_after


def test_visible_page_published_in_published_domain(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    db.flush()
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(db, page, user_id="editor", role="analyst")
    seen = visible_page(db, page, user_id="stranger", role="analyst")
    assert seen.id == page.id


def test_visible_page_draft_to_owner(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import create_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    db.flush()
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    seen = visible_page(db, page, user_id="owner-u", role="analyst")
    assert seen.id == page.id


def test_visible_page_owner_denied_draft_in_draft_domain(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import PageError, create_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    assert domain.status == "draft"
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="DraftOnly",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    assert page.status == "draft"
    with pytest.raises(PageError, match="That page is not available."):
        visible_page(db, page, user_id="owner-u", role="analyst")


def test_visible_page_draft_and_draft_domain_to_grant_holder(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    draft_page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="DraftOnly",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    seen_draft = visible_page(db, draft_page, user_id="editor", role="analyst")
    assert seen_draft.id == draft_page.id

    domain.status = "published"
    db.flush()
    published_in_draft_domain = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="PubInDraftDom",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    publish_page(db, published_in_draft_domain, user_id="editor", role="analyst")
    domain.status = "draft"
    db.flush()
    seen_pub = visible_page(db, published_in_draft_domain, user_id="editor", role="analyst")
    assert seen_pub.id == published_in_draft_domain.id

    grant(db, "ws", "dom-admin", "manage_domain", domain_id=domain.id)
    seen_manage_domain = visible_page(db, draft_page, user_id="dom-admin", role="analyst")
    assert seen_manage_domain.id == draft_page.id


def test_visible_page_unavailable_to_other_member(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import PageError, create_page, publish_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Secret",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    with pytest.raises(PageError, match="That page is not available."):
        visible_page(db, page, user_id="stranger", role="analyst")

    domain.status = "published"
    db.flush()
    publish_page(db, page, user_id="editor", role="analyst")
    domain.status = "draft"
    db.flush()
    with pytest.raises(PageError, match="That page is not available."):
        visible_page(db, page, user_id="stranger", role="analyst")


def test_create_page_foreign_domain_raises(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import PageError, create_page

    foreign = create_domain(db, "other-ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(PageError, match="Choose a domain in this workspace."):
        create_page(
            db,
            "ws",
            domain_id=foreign.id,
            title="Revenue",
            description=None,
            body=None,
            synonyms=[],
            actor="u",
        )


def test_visible_page_owner_denied_published_page_in_draft_domain(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import PageError, create_page, publish_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    domain.status = "published"
    db.flush()
    publish_page(db, page, user_id="editor", role="analyst")
    domain.status = "draft"
    db.flush()
    with pytest.raises(PageError, match="That page is not available."):
        visible_page(db, page, user_id="owner-u", role="analyst")


def test_visible_page_manage_domain_sees_published_page_in_draft_domain(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page, visible_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    grant(db, "ws", "dom-admin", "manage_domain", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    domain.status = "published"
    db.flush()
    publish_page(db, page, user_id="editor", role="analyst")
    domain.status = "draft"
    db.flush()
    seen = visible_page(db, page, user_id="dom-admin", role="analyst")
    assert seen.id == page.id


def test_unpublish_page_grant_and_effect(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant
    from app.ontology.context.pages import create_page, publish_page, unpublish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(db, page, user_id="editor", role="analyst")
    with pytest.raises(GrantError, match="You cannot change this domain."):
        unpublish_page(db, page, user_id="stranger", role="analyst")
    unpublish_page(db, page, user_id="editor", role="analyst")
    assert page.status == "draft"
    assert page.published_at is None


def test_delete_page_grant_and_effect(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant
    from app.ontology.context.pages import create_page, delete_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    page_id = page.id
    with pytest.raises(GrantError, match="You cannot change this domain."):
        delete_page(db, page, user_id="stranger", role="analyst")
    delete_page(db, page, user_id="editor", role="analyst")
    assert db.get(OntologyPage, page_id) is None


def test_publish_page_succeeds_with_manage_domain_only(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "dom-admin", "manage_domain", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(db, page, user_id="dom-admin", role="analyst")
    assert page.status == "published"
    assert page.published_at is not None


def test_create_page_missing_domain_raises(db):
    from app.ontology.context.pages import PageError, create_page

    with pytest.raises(PageError, match="Choose a domain in this workspace."):
        create_page(
            db,
            "ws",
            domain_id="missing-domain-id",
            title="Revenue",
            description=None,
            body=None,
            synonyms=[],
            actor="u",
        )


def _cert_rows(db, workspace_id="ws", asset_kind="table", asset_id="asset-1"):
    return (
        db.execute(
            select(OntologyCertification).where(
                OntologyCertification.workspace_id == workspace_id,
                OntologyCertification.asset_kind == asset_kind,
                OntologyCertification.asset_id == asset_id,
            )
        )
        .scalars()
        .all()
    )


def test_set_certification_certified_inserts_one_row(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=finance.id)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[finance.id],
    )
    rows = _cert_rows(db)
    assert len(rows) == 1
    assert rows[0].status == "certified"


def test_set_certification_deprecated_updates_same_row(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=finance.id)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[finance.id],
    )
    row_id = _cert_rows(db)[0].id
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="deprecated",
        domain_ids=[finance.id],
    )
    rows = _cert_rows(db)
    assert len(rows) == 1
    assert rows[0].id == row_id
    assert rows[0].status == "deprecated"


def test_set_certification_none_deletes_row(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=finance.id)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[finance.id],
    )
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="none",
        domain_ids=[finance.id],
    )
    assert _cert_rows(db) == []


def test_set_certification_none_without_row_is_no_op(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.grants import grant

    grant(db, "ws", "certifier", "certify", domain_id=None)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="none",
        domain_ids=[],
    )
    assert _cert_rows(db) == []


def test_set_certification_bad_status_raises(db):
    from app.ontology.context.certification import CertError, set_certification
    from app.ontology.context.grants import grant

    grant(db, "ws", "certifier", "certify", domain_id=None)
    with pytest.raises(CertError, match="Choose certified, deprecated, or none."):
        set_certification(
            db,
            "ws",
            user_id="certifier",
            role="analyst",
            kind="table",
            asset_id="asset-1",
            status="pending",
            domain_ids=[],
        )


def test_set_certification_bad_kind_raises(db):
    from app.ontology.context.certification import CertError, set_certification
    from app.ontology.context.grants import grant

    grant(db, "ws", "certifier", "certify", domain_id=None)
    with pytest.raises(
        CertError,
        match="Choose a table, dashboard, notebook, query, agent, metric view, or page.",
    ):
        set_certification(
            db,
            "ws",
            user_id="certifier",
            role="analyst",
            kind="widget",
            asset_id="asset-1",
            status="certified",
            domain_ids=[],
        )


def test_set_certification_analyst_without_grant_raises(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    with pytest.raises(GrantError, match="You cannot change this domain."):
        set_certification(
            db,
            "ws",
            user_id="stranger",
            role="analyst",
            kind="table",
            asset_id="asset-1",
            status="certified",
            domain_ids=[finance.id],
        )


def test_set_certification_analyst_with_domain_grant_succeeds(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=finance.id)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[finance.id],
    )
    assert len(_cert_rows(db)) == 1


def test_set_certification_workspace_wide_grant_empty_domain_ids(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.grants import grant

    grant(db, "ws", "certifier", "certify", domain_id=None)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[],
    )
    assert len(_cert_rows(db)) == 1


def test_set_certification_parent_grant_covers_child_domain_id(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant

    finance = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    tax = create_domain(db, "ws", name="Tax", parent_id=finance.id, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=finance.id)
    set_certification(
        db,
        "ws",
        user_id="certifier",
        role="analyst",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[tax.id],
    )
    assert len(_cert_rows(db)) == 1


def test_set_certification_foreign_domain_grant_denied(db):
    from app.ontology.context.certification import set_certification
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import GrantError, grant

    foreign = create_domain(db, "other-ws", name="Finance", parent_id=None, actor="u")
    grant(db, "ws", "certifier", "certify", domain_id=foreign.id)
    with pytest.raises(GrantError, match="You cannot change this domain."):
        set_certification(
            db,
            "ws",
            user_id="certifier",
            role="analyst",
            kind="table",
            asset_id="asset-1",
            status="certified",
            domain_ids=[foreign.id],
        )


def test_set_certification_workspace_admin_without_grant(db):
    from app.ontology.context.certification import set_certification

    set_certification(
        db,
        "ws",
        user_id="admin-u",
        role="workspace_admin",
        kind="table",
        asset_id="asset-1",
        status="certified",
        domain_ids=[],
    )
    assert len(_cert_rows(db)) == 1
