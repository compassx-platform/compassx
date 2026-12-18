"""Unit tests for workspace-scoped ontology context tables."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import JSON, create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import AccountBase as Base, SystemBase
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
from app.ontology.models.ontology import OntologyAssetOpen, OntologySnippet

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

SNIPPET_TABLES = [
    OntologySnippet.__table__,
    OntologyAssetOpen.__table__,
]

UTC = timezone.utc
NOW = datetime(2026, 6, 15, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine, tables=CONTEXT_TABLES)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def account_db(db):
    Base.metadata.create_all(db.get_bind(), tables=SNIPPET_TABLES)
    yield db


@pytest.fixture
def system_db():
    from app.agent_runtime.models import AgentRuntimeSessionDB
    from app.ask.models import AskConversation, AskMessage

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _attach(dbapi_conn, _rec):
        dbapi_conn.execute("ATTACH DATABASE ':memory:' AS ai")

    result_col = AskMessage.__table__.c.result
    trace_col = AskMessage.__table__.c.trace
    orig_result, orig_trace = result_col.type, trace_col.type
    result_col.type = JSON()
    trace_col.type = JSON()
    try:
        SystemBase.metadata.create_all(
            engine,
            tables=[
                AskConversation.__table__,
                AskMessage.__table__,
                AgentRuntimeSessionDB.__table__,
            ],
        )
    finally:
        result_col.type = orig_result
        trace_col.type = orig_trace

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


def _snippet(
    snippet_id: str,
    *,
    title: str = "Revenue table",
    body: str = "revenue facts",
    catalog: str = "main",
    asset_name: str = "revenue",
) -> OntologySnippet:
    return OntologySnippet(
        id=snippet_id,
        asset_kind="table",
        catalog_name=catalog,
        schema_name="sales",
        asset_name=asset_name,
        full_name=f"{catalog}.sales.{asset_name}",
        title=title,
        body=body,
        origin="auto",
    )


def _published_domain_page(db, *, certified: bool = False, deprecated: bool = False):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    db.flush()
    grant(db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page = create_page(
        db,
        "ws",
        domain_id=domain.id,
        title="Revenue playbook",
        description="monthly revenue guidance",
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(db, page, user_id="editor", role="analyst")
    if certified:
        db.add(
            OntologyCertification(
                workspace_id="ws",
                asset_kind="page",
                asset_id=page.id,
                status="certified",
            )
        )
    if deprecated:
        db.add(
            OntologyCertification(
                workspace_id="ws",
                asset_kind="page",
                asset_id=page.id,
                status="deprecated",
            )
        )
    db.flush()
    return page


def test_rank_context_certified_page_ahead_of_revenue_snippet(db):
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    page = _published_domain_page(db, certified=True)
    plain = OntologyPage(
        workspace_id="ws",
        domain_id=page.domain_id,
        title="Revenue overview",
        description="revenue notes",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    db.add(plain)
    db.add(
        OntologyCertification(
            workspace_id="ws",
            asset_kind="table",
            asset_id="snip-cert",
            status="certified",
        )
    )
    certified_snippet = _snippet("snip-cert", title="Revenue dashboard")
    plain_snippet = _snippet("snip-plain", title="Revenue extra")
    deprecated = _snippet(
        "snip-old",
        title="Revenue legacy",
        body="more revenue detail than anyone needs here",
    )
    db.add(
        OntologyCertification(
            workspace_id="ws",
            asset_kind="table",
            asset_id="snip-old",
            status="deprecated",
        )
    )
    db.flush()

    hits = rank_context(
        "revenue",
        [RankPage(page=page, certification="certified"), RankPage(page=plain)],
        [
            RankSnippet(snippet=certified_snippet, certification="certified"),
            RankSnippet(snippet=plain_snippet),
            RankSnippet(snippet=deprecated, certification="deprecated"),
        ],
    )
    kinds = [hit["kind"] for hit in hits]
    assert kinds[0] == "page" and hits[0]["id"] == page.id
    assert hits[1]["id"] == plain.id
    assert hits[2]["kind"] == "snippet" and hits[2]["id"] == "snip-cert"
    assert hits[-1]["id"] == "snip-old"


def test_rank_context_short_token_matches_nothing():
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    page = OntologyPage(
        workspace_id="ws",
        domain_id="d",
        title="Revenue",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    snippet = _snippet("s1")
    assert rank_context("rev", [RankPage(page=page)], [RankSnippet(snippet=snippet)]) == []


def test_rank_context_caps_snippets_at_twenty():
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    deprecated_page = OntologyPage(
        workspace_id="ws",
        domain_id="d",
        title="Revenue tombstone page",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    snippets = [
        RankSnippet(snippet=_snippet(f"s{i:02d}", title=f"revenue item {i:02d}"))
        for i in range(21)
    ]
    hits = rank_context(
        "revenue",
        [RankPage(page=deprecated_page, certification="deprecated")],
        snippets,
    )
    assert sum(1 for hit in hits if hit["kind"] == "snippet") == 20
    assert len(hits) == 21
    assert hits[-1] == {
        "kind": "page",
        "id": deprecated_page.id,
        "title": deprecated_page.title,
    }
    dropped = {f"revenue item {i:02d}" for i in range(21)} - {
        hit["title"] for hit in hits if hit["kind"] == "snippet"
    }
    assert dropped == {"revenue item 20"}


def test_rank_context_bands_overlap_and_order(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    domain = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    db.flush()
    published_page = OntologyPage(
        workspace_id="ws",
        domain_id=domain.id,
        title="Zebra revenue",
        description=None,
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    draft_page = OntologyPage(
        workspace_id="ws",
        domain_id=domain.id,
        title="Alpha revenue",
        description=None,
        synonyms=[],
        status="draft",
        owner_id="u",
        created_by="u",
    )
    deprecated_page = OntologyPage(
        workspace_id="ws",
        domain_id=domain.id,
        title="Alpha archive",
        description="revenue forecast extra overlap here",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    db.add_all([published_page, draft_page, deprecated_page])
    db.flush()
    plain_snippet = _snippet(
        "plain-snip",
        title="Snippet plain",
        body="revenue notes only",
    )
    deprecated_snippet = _snippet(
        "dep-snip",
        title="Snippet deprecated",
        body="revenue forecast combined",
    )
    db.flush()

    hits = rank_context(
        "revenue forecast",
        [
            RankPage(page=published_page),
            RankPage(page=draft_page),
            RankPage(page=deprecated_page, certification="deprecated"),
        ],
        [
            RankSnippet(snippet=plain_snippet),
            RankSnippet(snippet=deprecated_snippet, certification="deprecated"),
        ],
    )
    ids = [hit["id"] for hit in hits]
    assert ids.index("plain-snip") < ids.index("dep-snip")
    assert ids.index(published_page.id) < ids.index(draft_page.id)
    assert ids.index("plain-snip") < ids.index(deprecated_page.id)


def test_rank_context_within_band_overlap_before_title():
    from app.ontology.context.search import RankSnippet, rank_context

    alpha = _snippet("alpha-snip", title="Alpha notes", body="revenue")
    zebra = _snippet("zebra-snip", title="Zebra notes", body="revenue forecast")
    hits = rank_context(
        "revenue forecast",
        [],
        [RankSnippet(snippet=alpha), RankSnippet(snippet=zebra)],
    )
    assert [hit["id"] for hit in hits] == ["zebra-snip", "alpha-snip"]


def test_rank_context_matches_description_synonym_and_body():
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    description_page = OntologyPage(
        workspace_id="ws",
        domain_id="d",
        title="Guide",
        description="hidden revenue clue",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    synonym_page = OntologyPage(
        workspace_id="ws",
        domain_id="d",
        title="Index",
        description="nothing here",
        synonyms=["Revenue alias"],
        status="published",
        owner_id="u",
        created_by="u",
    )
    body_snippet = _snippet("body-only", title="Table", body="stores revenue totals")
    hits = rank_context(
        "revenue",
        [RankPage(page=description_page), RankPage(page=synonym_page)],
        [RankSnippet(snippet=body_snippet)],
    )
    hit_ids = {hit["id"] for hit in hits}
    assert hit_ids == {description_page.id, synonym_page.id, "body-only"}


def test_rank_context_no_hits_for_stopwords_or_missing_overlap():
    from app.ontology.context.search import RankPage, RankSnippet, rank_context

    page = OntologyPage(
        workspace_id="ws",
        domain_id="d",
        title="Revenue",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    snippet = _snippet("s1")
    pages = [RankPage(page=page)]
    snippets = [RankSnippet(snippet=snippet)]
    assert rank_context("widget inventory", pages, snippets) == []
    assert rank_context("what is the data", pages, snippets) == []


def test_search_context_hides_draft_when_grant_domain_is_in_other_workspace(
    account_db,
):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.search import search_context

    foreign = create_domain(account_db, "other-ws", name="Finance", parent_id=None, actor="u")
    foreign.status = "published"
    account_db.flush()
    grant(account_db, "ws", "analyst-u", "manage_pages", domain_id=foreign.id)
    draft_page = OntologyPage(
        workspace_id="ws",
        domain_id=foreign.id,
        title="Hidden revenue draft",
        description="revenue",
        synonyms=[],
        status="draft",
        owner_id="owner-u",
        created_by="u",
    )
    account_db.add(draft_page)
    account_db.flush()

    def allow(*_args, **_kwargs):
        return True

    hits = search_context(
        account_db, "ws", "analyst-u", "analyst", "revenue", "sess", can=allow
    )
    assert not any(hit.get("id") == draft_page.id for hit in hits)


def test_search_context_shows_draft_when_grant_domain_row_is_missing(account_db):
    from app.ontology.context.grants import grant
    from app.ontology.context.search import search_context

    missing_domain_id = "missing-domain-grant-target"
    grant(account_db, "ws", "analyst-u", "manage_pages", domain_id=missing_domain_id)
    draft_page = OntologyPage(
        workspace_id="ws",
        domain_id=missing_domain_id,
        title="Visible revenue draft",
        description="revenue",
        synonyms=[],
        status="draft",
        owner_id="owner-u",
        created_by="u",
    )
    account_db.add(draft_page)
    account_db.flush()

    def allow(*_args, **_kwargs):
        return True

    hits = search_context(
        account_db, "ws", "analyst-u", "analyst", "revenue", "sess", can=allow
    )
    assert any(hit.get("id") == draft_page.id for hit in hits)


def test_search_context_writes_feedback_and_respects_visibility(account_db):
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page
    from app.ontology.context.search import search_context
    from app.ontology.context.domains import create_domain

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    assert domain.status == "draft"
    page = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Secret revenue notes",
        description="revenue",
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    def allow(*_args, **_kwargs):
        return False

    analyst_hits = search_context(
        account_db,
        "ws",
        "analyst-u",
        "analyst",
        "revenue",
        "sess-1",
        can=allow,
    )
    assert analyst_hits == []
    account_db.add(_snippet("snip-1"))
    account_db.flush()
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=domain.id)

    def allow_all(*_args, **_kwargs):
        return True

    admin_hits = search_context(
        account_db,
        "ws",
        "dom-admin",
        "analyst",
        "revenue",
        "sess-2",
        can=allow_all,
    )
    assert any(hit["kind"] == "page" and hit["id"] == page.id for hit in admin_hits)
    rows = account_db.execute(select(OntologyFeedback)).scalars().all()
    assert len(rows) == 2
    latest = sorted(rows, key=lambda row: row.created_at)[-1]
    assert any(
        item == {"kind": "page", "id": page.id} for item in latest.retrieved
    )
    assert latest.cited == []


def test_search_context_visible_catalogs_drops_other_catalog_even_when_can_allows(
    account_db,
):
    from app.ontology.context.search import search_context

    account_db.add(
        _snippet("keep", catalog="visible", asset_name="keep_tbl", title="Revenue keep")
    )
    account_db.add(
        _snippet("drop", catalog="other", asset_name="drop_tbl", title="Revenue drop")
    )
    account_db.flush()

    def allow_all(*_args, **_kwargs):
        return True

    hits = search_context(
        account_db,
        "ws",
        "u",
        "analyst",
        "revenue",
        "sess",
        can=allow_all,
        visible_catalogs={"visible"},
    )
    ids = {hit["id"] for hit in hits}
    assert ids == {"keep"}


def test_search_context_can_denies_snippet_even_when_catalog_visible(account_db):
    from app.ontology.context.search import search_context

    account_db.add(
        _snippet(
            "denied",
            catalog="visible",
            asset_name="denied_tbl",
            title="Revenue denied",
        )
    )
    account_db.flush()

    def deny(*_args, **_kwargs):
        return False

    hits = search_context(
        account_db,
        "ws",
        "u",
        "analyst",
        "revenue",
        "sess",
        can=deny,
        visible_catalogs={"visible"},
    )
    assert hits == []


def test_search_context_certified_page_outranks_certified_snippet(account_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page
    from app.ontology.context.search import search_context

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    domain.status = "published"
    account_db.flush()
    grant(account_db, "ws", "editor", "manage_pages", domain_id=domain.id)
    page_alpha = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Alpha revenue",
        description="revenue",
        body=None,
        synonyms=[],
        actor="u",
    )
    page_zebra = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Zebra revenue",
        description="revenue",
        body=None,
        synonyms=[],
        actor="u",
    )
    publish_page(account_db, page_alpha, user_id="editor", role="analyst")
    publish_page(account_db, page_zebra, user_id="editor", role="analyst")
    account_db.add(
        OntologyCertification(
            workspace_id="ws",
            asset_kind="page",
            asset_id=page_zebra.id,
            status="certified",
        )
    )
    account_db.add(
        _snippet("snip-alpha", title="Alpha revenue", asset_name="snip_alpha")
    )
    account_db.add(
        _snippet("snip-zebra", title="Zebra revenue", asset_name="snip_zebra")
    )
    account_db.add(
        OntologyCertification(
            workspace_id="ws",
            asset_kind="table",
            asset_id="snip-zebra",
            status="certified",
        )
    )
    account_db.flush()

    def allow(*_args, **_kwargs):
        return True

    hits = search_context(
        account_db, "ws", "u", "analyst", "revenue", "sess", can=allow
    )
    page_hits = [hit for hit in hits if hit["kind"] == "page"]
    snippet_hits = [hit for hit in hits if hit["kind"] == "snippet"]
    assert [hit["id"] for hit in page_hits] == [page_zebra.id, page_alpha.id]
    assert [hit["id"] for hit in snippet_hits] == ["snip-zebra", "snip-alpha"]


def test_submit_feedback_updates_row_without_changing_snippet_body(account_db):
    from app.ontology.context.search import search_context, submit_feedback

    snippet = _snippet("body-snippet", body="original body text")
    account_db.add(snippet)
    account_db.flush()

    def allow(*_args, **_kwargs):
        return True

    search_context(
        account_db, "ws", "u", "analyst", "revenue", "sess-a", can=allow
    )
    submit_feedback(
        account_db,
        "ws",
        "u",
        "sess-a",
        [{"kind": "snippet", "id": snippet.id}],
        True,
    )
    row = account_db.execute(select(OntologyFeedback)).scalar_one()
    assert row.cited == [{"kind": "snippet", "id": snippet.id}]
    assert row.useful is True
    assert account_db.get(OntologySnippet, snippet.id).body == "original body text"


def test_submit_feedback_without_row_raises(account_db):
    from app.ontology.context.search import submit_feedback

    with pytest.raises(ValueError, match="No feedback row exists for this turn."):
        submit_feedback(account_db, "ws", "u", "missing", [], True)


def test_suggestions_add_to_domain_recent_open_and_write_page(account_db):
    from app.ontology.context.grants import grant
    from app.ontology.context.suggestions import suggestions_for

    account_db.add(
        OntologyAssetOpen(
            id="open-1",
            asset_kind="table",
            catalog_name="main",
            schema_name="sales",
            asset_name="orders",
            open_count=3,
            last_opened_at=NOW - timedelta(days=2),
        )
    )
    account_db.add(_snippet("cite-snippet", title="Unique widget revenue"))
    account_db.add(
        OntologyFeedback(
            workspace_id="ws",
            session_id="s",
            user_id="u",
            question="q",
            retrieved=[],
            cited=[{"kind": "snippet", "id": "cite-snippet"}],
            useful=True,
            created_at=NOW - timedelta(days=1),
        )
    )
    account_db.flush()
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=None)

    admin = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    add_ids = {
        item["asset_id"] for item in admin if item["action"] == "add_to_domain"
    }
    assert "open-1" in add_ids
    analyst = suggestions_for(account_db, "ws", "analyst-u", "analyst", now=NOW)
    assert "add_to_domain" not in {item["action"] for item in analyst}
    assert any(item["action"] == "write_page" for item in analyst)


def test_suggestions_add_to_domain_open_age_and_cited_fallback(account_db):
    from app.ontology.context.grants import grant
    from app.ontology.context.suggestions import suggestions_for

    account_db.add(
        OntologyAssetOpen(
            id="open-stale",
            asset_kind="table",
            catalog_name="main",
            schema_name="sales",
            asset_name="stale",
            open_count=1,
            last_opened_at=NOW - timedelta(days=40),
        )
    )
    account_db.add(
        OntologyAssetOpen(
            id="open-none",
            asset_kind="table",
            catalog_name="main",
            schema_name="sales",
            asset_name="never",
            open_count=0,
            last_opened_at=None,
        )
    )
    account_db.add(
        OntologyAssetOpen(
            id="open-cited",
            asset_kind="dashboard",
            catalog_name="main",
            schema_name="ops",
            asset_name="dash",
            open_count=1,
            last_opened_at=NOW - timedelta(days=40),
        )
    )
    account_db.add(
        OntologyFeedback(
            workspace_id="ws",
            session_id="cite-open",
            user_id="u",
            question="q",
            retrieved=[],
            cited=[{"kind": "dashboard", "id": "open-cited"}],
            useful=True,
            created_at=NOW - timedelta(days=1),
        )
    )
    account_db.flush()
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=None)
    items = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    add_ids = {
        item["asset_id"] for item in items if item["action"] == "add_to_domain"
    }
    assert "open-stale" not in add_ids
    assert "open-none" not in add_ids
    assert "open-cited" in add_ids


def test_suggestions_add_to_domain_requires_workspace_wide_manage_domain(
    account_db,
):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.suggestions import suggestions_for

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.add(
        OntologyAssetOpen(
            id="open-local",
            asset_kind="table",
            catalog_name="main",
            schema_name="sales",
            asset_name="local",
            open_count=1,
            last_opened_at=NOW,
        )
    )
    account_db.flush()
    grant(account_db, "ws", "dom-editor", "manage_domain", domain_id=domain.id)
    items = suggestions_for(account_db, "ws", "dom-editor", "analyst", now=NOW)
    assert "add_to_domain" not in {item["action"] for item in items}


def test_suggestions_domain_asset_suppresses_add_to_domain(account_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.suggestions import suggestions_for

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.add(
        OntologyAssetOpen(
            id="open-2",
            asset_kind="table",
            catalog_name="main",
            schema_name="sales",
            asset_name="orders",
            open_count=1,
            last_opened_at=NOW,
        )
    )
    account_db.add(
        OntologyDomainAsset(
            workspace_id="ws",
            domain_id=domain.id,
            asset_kind="table",
            asset_id="open-2",
        )
    )
    account_db.flush()
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=None)
    items = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    assert not any(
        item.get("asset_id") == "open-2" for item in items if item["action"] == "add_to_domain"
    )


def _write_page_setup(
    account_db,
    *,
    snippet_id: str,
    snippet_title: str,
    pages: list[OntologyPage],
) -> list[dict]:
    from app.ontology.context.suggestions import suggestions_for

    domain = OntologyDomain(
        workspace_id="ws",
        parent_id=None,
        name=f"Dom-{snippet_id}",
        status="published",
        depth=1,
        created_by="u",
    )
    account_db.add(domain)
    account_db.flush()
    for page in pages:
        page.domain_id = domain.id
        account_db.add(page)
    account_db.add(
        _snippet(snippet_id, title=snippet_title, asset_name=f"asset_{snippet_id}")
    )
    account_db.add(
        OntologyFeedback(
            workspace_id="ws",
            session_id=f"s-{snippet_id}",
            user_id="u",
            question="q",
            retrieved=[],
            cited=[{"kind": "snippet", "id": snippet_id}],
            useful=True,
            created_at=NOW,
        )
    )
    account_db.flush()
    return suggestions_for(account_db, "ws", "u", "analyst", now=NOW)


def test_suggestions_write_page_token_rules(account_db):
    cataloging_items = _write_page_setup(
        account_db,
        snippet_id="snip-catalog",
        snippet_title="catalog",
        pages=[
            OntologyPage(
                workspace_id="ws",
                domain_id="pending",
                title="Cataloging",
                synonyms=[],
                status="published",
                owner_id="u",
                created_by="u",
            )
        ],
    )
    assert any(
        item.get("snippet_id") == "snip-catalog"
        for item in cataloging_items
        if item["action"] == "write_page"
    )

    description_only = _write_page_setup(
        account_db,
        snippet_id="snip-desc",
        snippet_title="catalog",
        pages=[
            OntologyPage(
                workspace_id="ws",
                domain_id="pending",
                title="Lookup",
                description="catalog notes in description only",
                synonyms=[],
                status="published",
                owner_id="u",
                created_by="u",
            )
        ],
    )
    assert any(
        item.get("snippet_id") == "snip-desc"
        for item in description_only
        if item["action"] == "write_page"
    )

    draft_title = _write_page_setup(
        account_db,
        snippet_id="snip-draft",
        snippet_title="catalog",
        pages=[
            OntologyPage(
                workspace_id="ws",
                domain_id="pending",
                title="catalog",
                synonyms=[],
                status="draft",
                owner_id="u",
                created_by="u",
            )
        ],
    )
    assert any(
        item.get("snippet_id") == "snip-draft"
        for item in draft_title
        if item["action"] == "write_page"
    )

    synonym_hit = _write_page_setup(
        account_db,
        snippet_id="snip-syn",
        snippet_title="catalog",
        pages=[
            OntologyPage(
                workspace_id="ws",
                domain_id="pending",
                title="Lookup",
                synonyms=["catalog"],
                status="published",
                owner_id="u",
                created_by="u",
            )
        ],
    )
    assert not any(
        item.get("snippet_id") == "snip-syn"
        for item in synonym_hit
        if item["action"] == "write_page"
    )


def test_suggestions_review_domain_thresholds(account_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.suggestions import suggestions_for

    def _seed_feedback(domain, page_id: str, count: int, cited_rows: int) -> None:
        retrieved = [{"kind": "page", "id": page_id}]
        for idx in range(count):
            account_db.add(
                OntologyFeedback(
                    workspace_id="ws",
                    session_id=f"{domain.id}-{idx}",
                    user_id="u",
                    question="q",
                    retrieved=retrieved,
                    cited=[{"kind": "page", "id": page_id}] if idx < cited_rows else [],
                    useful=None,
                    created_at=NOW - timedelta(hours=idx),
                )
            )
        account_db.flush()

    domain_five = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    page_five = OntologyPage(
        workspace_id="ws",
        domain_id=domain_five.id,
        title="Link page",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    account_db.add(page_five)
    account_db.flush()
    _seed_feedback(domain_five, page_five.id, 5, 0)
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=domain_five.id)
    items = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    assert any(
        item["action"] == "review_domain" and item["domain_id"] == domain_five.id
        for item in items
    )

    domain_one_cited = create_domain(
        account_db, "ws", name="Risk", parent_id=None, actor="u"
    )
    page_one = OntologyPage(
        workspace_id="ws",
        domain_id=domain_one_cited.id,
        title="Risk page",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    account_db.add(page_one)
    account_db.flush()
    _seed_feedback(domain_one_cited, page_one.id, 5, 1)
    grant(
        account_db, "ws", "dom-admin", "manage_domain", domain_id=domain_one_cited.id
    )
    items_one = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    assert any(
        item["action"] == "review_domain"
        and item["domain_id"] == domain_one_cited.id
        for item in items_one
    )

    domain_four = create_domain(account_db, "ws", name="Sales", parent_id=None, actor="u")
    page_four = OntologyPage(
        workspace_id="ws",
        domain_id=domain_four.id,
        title="Four",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    account_db.add(page_four)
    account_db.flush()
    _seed_feedback(domain_four, page_four.id, 4, 0)
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=domain_four.id)
    items_four = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    assert not any(
        item["action"] == "review_domain" and item["domain_id"] == domain_four.id
        for item in items_four
    )

    domain_cited = create_domain(account_db, "ws", name="Ops", parent_id=None, actor="u")
    page_cited = OntologyPage(
        workspace_id="ws",
        domain_id=domain_cited.id,
        title="Cited",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    account_db.add(page_cited)
    account_db.flush()
    _seed_feedback(domain_cited, page_cited.id, 5, 2)
    grant(account_db, "ws", "dom-admin", "manage_domain", domain_id=domain_cited.id)
    items_cited = suggestions_for(account_db, "ws", "dom-admin", "analyst", now=NOW)
    assert not any(
        item["action"] == "review_domain" and item["domain_id"] == domain_cited.id
        for item in items_cited
    )

    analyst_items = suggestions_for(
        account_db, "ws", "stranger", "analyst", now=NOW
    )
    assert "review_domain" not in {item["action"] for item in analyst_items}


def test_health_counts_ask_and_agent_sessions(account_db, system_db):
    from app.agent_runtime.models import AgentRuntimeSessionDB
    from app.ask.models import AskConversation, AskMessage
    from app.ontology.context.search import health_counts

    conv = AskConversation(workspace_id="ws", user_id="u", title="t")
    other = AskConversation(workspace_id="other", user_id="u", title="t")
    system_db.add_all([conv, other])
    system_db.flush()
    system_db.add_all(
        [
            AskMessage(
                conversation_id=conv.id,
                role="assistant",
                content="answer",
                created_at=NOW - timedelta(days=1),
            ),
            AskMessage(
                conversation_id=conv.id,
                role="user",
                content="question",
                created_at=NOW - timedelta(days=1),
            ),
            AskMessage(
                conversation_id=other.id,
                role="assistant",
                content="elsewhere",
                created_at=NOW - timedelta(days=1),
            ),
            AskMessage(
                conversation_id=conv.id,
                role="assistant",
                content="old",
                created_at=NOW - timedelta(days=40),
            ),
        ]
    )
    system_db.add(
        AgentRuntimeSessionDB(
            id="agent-1",
            workspace_id="ws",
            title="t",
            sandbox_id="sb",
            status="active",
            created_at=NOW,
            updated_at=NOW - timedelta(days=2),
            messages=[{"role": "assistant", "content": "done"}],
        )
    )
    system_db.add(
        AgentRuntimeSessionDB(
            id="agent-2",
            workspace_id="ws",
            title="t2",
            sandbox_id="sb2",
            status="active",
            created_at=NOW,
            updated_at=NOW - timedelta(days=2),
            messages=[{"role": "user", "content": "only user"}],
        )
    )
    system_db.flush()
    account_db.add(
        OntologyFeedback(
            workspace_id="ws",
            session_id="s",
            user_id="u",
            question="q",
            retrieved=[{"kind": "page", "id": "p1"}],
            cited=[],
            useful=None,
            created_at=NOW - timedelta(days=3),
        )
    )
    account_db.flush()

    counts = health_counts(account_db, system_db, "ws", now=NOW)
    assert counts["finished_turns"] == 2
    assert counts["retrieved"] == 1
    assert counts["cited"] == 0


def test_health_counts_domain_scoped_links(account_db, system_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.search import health_counts

    root = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    child = create_domain(account_db, "ws", name="Tax", parent_id=root.id, actor="u")
    grand = create_domain(account_db, "ws", name="VAT", parent_id=child.id, actor="u")
    child_page = OntologyPage(
        workspace_id="ws",
        domain_id=child.id,
        title="Child",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    grand_page = OntologyPage(
        workspace_id="ws",
        domain_id=grand.id,
        title="Grand",
        synonyms=[],
        status="published",
        owner_id="u",
        created_by="u",
    )
    account_db.add_all([child_page, grand_page])
    account_db.flush()
    account_db.add_all(
        [
            OntologyFeedback(
                workspace_id="ws",
                session_id="child-hit",
                user_id="u",
                question="q",
                retrieved=[{"kind": "page", "id": child_page.id}],
                cited=[{"kind": "page", "id": child_page.id}],
                useful=True,
                created_at=NOW,
            ),
            OntologyFeedback(
                workspace_id="ws",
                session_id="grand-hit",
                user_id="u",
                question="q",
                retrieved=[{"kind": "page", "id": grand_page.id}],
                cited=[],
                useful=None,
                created_at=NOW,
            ),
        ]
    )
    account_db.flush()

    scoped = health_counts(account_db, system_db, "ws", domain_id=root.id, now=NOW)
    assert scoped["retrieved"] == 1
    assert scoped["cited"] == 1
    assert scoped["finished_turns"] == health_counts(
        account_db, system_db, "ws", now=NOW
    )["finished_turns"]


def test_health_counts_domain_asset_linked_in_two_domains(account_db, system_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.search import health_counts

    root = create_domain(account_db, "ws", name="Root", parent_id=None, actor="u")
    sibling = create_domain(account_db, "ws", name="Sibling", parent_id=None, actor="u")
    child = create_domain(account_db, "ws", name="Child", parent_id=root.id, actor="u")
    grand = create_domain(account_db, "ws", name="Grand", parent_id=child.id, actor="u")
    asset_id = "shared-asset"
    account_db.add_all(
        [
            OntologyDomainAsset(
                workspace_id="ws",
                domain_id=sibling.id,
                asset_kind="table",
                asset_id=asset_id,
            ),
            OntologyDomainAsset(
                workspace_id="ws",
                domain_id=root.id,
                asset_kind="table",
                asset_id=asset_id,
            ),
        ]
    )
    account_db.add(
        OntologyDomainAsset(
            workspace_id="ws",
            domain_id=grand.id,
            asset_kind="table",
            asset_id="grand-only",
        )
    )
    account_db.add(
        OntologyFeedback(
            workspace_id="ws",
            session_id="dual-hit",
            user_id="u",
            question="q",
            retrieved=[{"kind": "table", "id": asset_id}],
            cited=[{"kind": "table", "id": "grand-only"}],
            useful=True,
            created_at=NOW,
        )
    )
    account_db.flush()

    scoped = health_counts(account_db, system_db, "ws", domain_id=root.id, now=NOW)
    assert scoped["retrieved"] == 1
    assert scoped["cited"] == 0


def test_health_counts_cited_workspace_and_agent_window_rules(account_db, system_db):
    from app.agent_runtime.models import AgentRuntimeSessionDB
    from app.ontology.context.search import health_counts

    system_db.add(
        AgentRuntimeSessionDB(
            id="agent-ws",
            workspace_id="other",
            title="t",
            sandbox_id="sb",
            status="active",
            created_at=NOW,
            updated_at=NOW - timedelta(days=1),
            messages=[{"role": "assistant", "content": "x"}],
        )
    )
    system_db.add(
        AgentRuntimeSessionDB(
            id="agent-old",
            workspace_id="ws",
            title="t",
            sandbox_id="sb",
            status="active",
            created_at=NOW,
            updated_at=NOW - timedelta(days=40),
            messages=[{"role": "assistant", "content": "x"}],
        )
    )
    system_db.add(
        AgentRuntimeSessionDB(
            id="agent-two",
            workspace_id="ws",
            title="t",
            sandbox_id="sb",
            status="active",
            created_at=NOW,
            updated_at=NOW - timedelta(days=1),
            messages=[
                {"role": "assistant", "content": "one"},
                {"role": "assistant", "content": "two"},
            ],
        )
    )
    system_db.flush()
    account_db.add_all(
        [
            OntologyFeedback(
                workspace_id="ws",
                session_id="cited",
                user_id="u",
                question="q",
                retrieved=[],
                cited=[{"kind": "page", "id": "p1"}],
                useful=True,
                created_at=NOW,
            ),
            OntologyFeedback(
                workspace_id="ws",
                session_id="uncited",
                user_id="u",
                question="q",
                retrieved=[],
                cited=[],
                useful=None,
                created_at=NOW,
            ),
        ]
    )
    account_db.flush()

    counts = health_counts(account_db, system_db, "ws", now=NOW)
    assert counts["finished_turns"] == 1
    assert counts["cited"] == 1


def test_list_domains_shows_drafts_only_with_grant(db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.search import list_domains

    published = create_domain(db, "ws", name="Finance", parent_id=None, actor="u")
    published.status = "published"
    draft = create_domain(db, "ws", name="Secret", parent_id=None, actor="u")
    foreign = create_domain(db, "other-ws", name="Elsewhere", parent_id=None, actor="u")
    foreign.status = "published"
    db.flush()

    analyst_names = {d.name for d in list_domains(db, "ws", "analyst-u", "analyst")}
    assert "Finance" in analyst_names
    assert "Secret" not in analyst_names
    assert "Elsewhere" not in analyst_names

    admin_names = {d.name for d in list_domains(db, "ws", "admin", "workspace_admin")}
    assert "Secret" in admin_names

    grant(db, "ws", "dom-admin", "manage_domain", domain_id=draft.id)
    granted = {d.name for d in list_domains(db, "ws", "dom-admin", "analyst")}
    assert "Secret" in granted


class _RouteWorkspace:
    def __init__(self, workspace_id: str, principal_id: str, principal_role: str):
        self.workspace_id = workspace_id
        self.principal_id = principal_id
        self.principal_role = principal_role


@pytest.fixture
def context_api(account_db, system_db):
    from types import SimpleNamespace

    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from app.database import get_account_db, get_system_db
    from app.governance.dependencies import Guard, current_workspace_id, get_guard
    from app.ontology.context.routes import router

    holder: SimpleNamespace = SimpleNamespace(workspace=None, guard_can=None)

    app = FastAPI()

    @app.middleware("http")
    async def _attach_workspace(request: Request, call_next):
        if holder.workspace is not None:
            request.state.workspace = holder.workspace
        return await call_next(request)

    def _account_db():
        yield account_db

    def _system_db():
        yield system_db

    def _workspace_id(request: Request) -> str:
        ctx = getattr(request.state, "workspace", None)
        return str(ctx.workspace_id)

    def _override_guard() -> Guard:
        class _StubGuard:
            def can(self, privilege, securable) -> bool:  # noqa: ANN001
                if holder.guard_can is None:
                    return False
                return bool(holder.guard_can(privilege, securable))

        return _StubGuard()  # type: ignore[return-value]

    app.dependency_overrides[get_account_db] = _account_db
    app.dependency_overrides[get_system_db] = _system_db
    app.dependency_overrides[current_workspace_id] = _workspace_id
    app.dependency_overrides[get_guard] = _override_guard
    app.include_router(router)

    client = TestClient(app)
    return client, holder


def _set_caller(holder, workspace_id="ws", principal_id="u", principal_role="analyst"):
    holder.workspace = _RouteWorkspace(workspace_id, principal_id, principal_role)


def _set_guard_allow_select(holder):
    from app.governance.privileges import Privilege

    def _allow(privilege, _securable):
        return privilege is Privilege.SELECT

    holder.guard_can = _allow


def test_route_get_domains_creates_general(context_api, account_db):
    client, holder = context_api
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.get("/api/v1/ontology/domains")
    assert response.status_code == 200
    names = {row["name"] for row in response.json()}
    assert "General" in names
    general = next(row for row in response.json() if row["name"] == "General")
    assert general["is_general"] is True
    assert general["status"] == "published"


def test_route_post_domain_analyst_forbidden(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.post("/api/v1/ontology/domains", json={"name": "Finance"})
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_post_domain_workspace_admin_draft(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="admin-u", principal_role="workspace_admin")
    response = client.post("/api/v1/ontology/domains", json={"name": "Finance"})
    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert response.json()["name"] == "Finance"


def test_route_post_page_analyst_draft(context_api, account_db):
    from app.ontology.context.domains import create_domain

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.commit()
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.post(
        "/api/v1/ontology/pages",
        json={"domain_id": domain.id, "title": "Revenue"},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "draft"


def test_route_publish_page_analyst_forbidden(context_api, account_db):
    from app.ontology.context.domains import create_domain

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.commit()
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    created = client.post(
        "/api/v1/ontology/pages",
        json={"domain_id": domain.id, "title": "Revenue"},
    ).json()
    response = client.post(f"/api/v1/ontology/pages/{created['id']}/publish")
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_put_certification_without_grant_forbidden(context_api, account_db):
    from app.ontology.context.domains import create_domain

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.commit()
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.put(
        "/api/v1/ontology/certifications",
        json={
            "kind": "table",
            "asset_id": "asset-1",
            "status": "certified",
            "domain_ids": [domain.id],
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_post_grants_analyst_forbidden(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.post(
        "/api/v1/ontology/grants",
        json={"principal_id": "editor", "permission": "manage_pages", "domain_id": None},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_post_grants_workspace_admin(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="admin-u", principal_role="workspace_admin")
    response = client.post(
        "/api/v1/ontology/grants",
        json={"principal_id": "editor", "permission": "manage_pages", "domain_id": None},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["principal_id"] == "editor"
    assert body["permission"] == "manage_pages"


def test_route_post_domain_bad_name_domain_error(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="admin-u", principal_role="workspace_admin")
    response = client.post("/api/v1/ontology/domains", json={"name": "9bad"})
    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Choose a domain name that starts with a letter."
    )


def test_route_get_health_counts(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="analyst-u", principal_role="analyst")
    response = client.get("/api/v1/ontology/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"finished_turns", "retrieved", "cited"}


def test_route_post_page_hides_existing_published_body(context_api, account_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    page = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body="SECRET",
        synonyms=[],
        actor="owner-u",
    )
    grant(account_db, "ws", "editor", "manage_pages", domain_id=domain.id)
    publish_page(account_db, page, user_id="editor", role="analyst")
    account_db.commit()
    _set_caller(holder, principal_id="stranger", principal_role="analyst")
    response = client.post(
        "/api/v1/ontology/pages",
        json={"domain_id": domain.id, "title": "revenue"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "That page is not available."
    assert "SECRET" not in response.text


def test_route_post_page_asset_owner_published_without_grant_forbidden(
    context_api, account_db
):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    page = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Revenue",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    grant(account_db, "ws", "editor", "manage_pages", domain_id=domain.id)
    publish_page(account_db, page, user_id="editor", role="analyst")
    account_db.commit()
    _set_caller(holder, principal_id="owner-u", principal_role="analyst")
    response = client.post(
        f"/api/v1/ontology/pages/{page.id}/assets",
        json={"role": "related", "asset_kind": "table", "asset_id": "tbl-1"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "You cannot change this domain."


def test_route_post_domain_asset_twice_keeps_session_usable(context_api, account_db):
    from app.ontology.context.domains import create_domain

    client, holder = context_api
    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.commit()
    _set_caller(holder, principal_id="admin-u", principal_role="workspace_admin")
    first = client.post(
        f"/api/v1/ontology/domains/{domain.id}/assets",
        json={"asset_kind": "table", "asset_id": "shared-asset"},
    )
    second = client.post(
        f"/api/v1/ontology/domains/{domain.id}/assets",
        json={"asset_kind": "table", "asset_id": "shared-asset"},
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    domains = client.get("/api/v1/ontology/domains")
    assert domains.status_code == 200


def test_route_get_pages_respects_visibility(context_api, account_db):
    from app.ontology.context.domains import create_domain
    from app.ontology.context.grants import grant
    from app.ontology.context.pages import create_page, publish_page

    client, holder = context_api
    draft_domain = create_domain(account_db, "ws", name="DraftDom", parent_id=None, actor="u")
    published_domain = create_domain(
        account_db, "ws", name="PubDom", parent_id=None, actor="u"
    )
    published_domain.status = "published"
    draft_page = create_page(
        account_db,
        "ws",
        domain_id=draft_domain.id,
        title="Draft notes",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    pub_in_draft = create_page(
        account_db,
        "ws",
        domain_id=draft_domain.id,
        title="Hidden pub",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    grant(account_db, "ws", "editor", "manage_pages", domain_id=draft_domain.id)
    publish_page(account_db, pub_in_draft, user_id="editor", role="analyst")
    pub_in_published = create_page(
        account_db,
        "ws",
        domain_id=published_domain.id,
        title="Visible pub",
        description=None,
        body=None,
        synonyms=[],
        actor="owner-u",
    )
    grant(account_db, "ws", "editor", "manage_pages", domain_id=published_domain.id)
    publish_page(account_db, pub_in_published, user_id="editor", role="analyst")
    account_db.commit()
    _set_caller(holder, principal_id="stranger", principal_role="analyst")
    response = client.get("/api/v1/ontology/pages")
    assert response.status_code == 200
    rows = response.json()
    ids = {row["id"] for row in rows}
    assert draft_page.id not in ids
    assert pub_in_draft.id not in ids
    visible = next(row for row in rows if row["id"] == pub_in_published.id)
    assert visible["certification"] == "none"


def test_route_publish_general_domain_forbidden(context_api):
    client, holder = context_api
    _set_caller(holder, principal_id="admin-u", principal_role="workspace_admin")
    domains = client.get("/api/v1/ontology/domains")
    general = next(row for row in domains.json() if row["name"] == "General")
    response = client.post(f"/api/v1/ontology/domains/{general['id']}/publish")
    assert response.status_code == 400
    assert response.json()["detail"] == "The General domain stays as it is."


def _sandbox_request(workspace_id: str = "ws"):
    from starlette.requests import Request

    return Request(
        {
            "type": "http",
            "headers": [(b"x-workspace-id", workspace_id.encode())],
            "method": "POST",
            "path": "/agent-runtime/sandbox/tools",
        }
    )


def _runtime_session(session_id: str, *, agent_type: str = "nova", actor_id: str = "owner-u"):
    from types import SimpleNamespace

    return SimpleNamespace(
        id=session_id,
        workspace_id="ws",
        agent_type=agent_type,
        sandbox_id="sb-1",
        messages=[SimpleNamespace(role="user", actor_id=actor_id, content="hi")],
        project_id=None,
    )


def test_ontology_search_limits_snippets_to_workspace_catalogs(
    account_db, system_db, monkeypatch
):
    import asyncio

    from app.agent_runtime.sandbox_tools import ontology_search_tool
    from app.catalog.models import CatalogWorkspaceBinding, UnifiedCatalog
    from app.database import AccountBase as CatalogBase

    CatalogBase.metadata.create_all(
        account_db.get_bind(),
        tables=[UnifiedCatalog.__table__, CatalogWorkspaceBinding.__table__],
    )
    visible_catalog = UnifiedCatalog(
        name="visible",
        created_by="u",
        all_workspaces=False,
    )
    other_catalog = UnifiedCatalog(
        name="other",
        created_by="u",
        all_workspaces=False,
    )
    account_db.add_all([visible_catalog, other_catalog])
    account_db.flush()
    account_db.add(
        CatalogWorkspaceBinding(
            catalog_id=visible_catalog.id,
            workspace_id="ws",
            privilege="READ_ONLY",
            bound_by="u",
        )
    )
    account_db.add(
        _snippet("keep", catalog="visible", asset_name="keep_tbl", title="Revenue keep")
    )
    account_db.add(
        _snippet("drop", catalog="other", asset_name="drop_tbl", title="Revenue drop")
    )
    account_db.commit()

    from app.ontology.context import search as search_module

    captured: dict = {}
    real_search_context = search_module.search_context

    def _spy_search_context(*args, **kwargs):
        captured.update(kwargs)
        return real_search_context(*args, **kwargs)

    monkeypatch.setattr(search_module, "search_context", _spy_search_context)

    class _SessionLocal:
        def __init__(self, db):
            self._db = db

        def __call__(self):
            return self._db

        def close(self):
            pass

    monkeypatch.setattr("app.database.AccountSessionLocal", _SessionLocal(account_db))
    monkeypatch.setattr("app.database.SystemSessionLocal", _SessionLocal(system_db))

    class _Perms:
        def can(self, *_args, **_kwargs):
            return True

    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools._runtime_guard",
        lambda *_args: (_Perms(), "owner-u", "analyst"),
    )

    session = _runtime_session("sess-search")
    result = asyncio.run(ontology_search_tool(session, {"question": "revenue"}))

    assert captured.get("visible_catalogs") is not None
    assert captured["visible_catalogs"] == {"visible"}
    assert {hit["id"] for hit in result["hits"]} == {"keep"}


def test_sandbox_ontology_create_page_returns_draft_id(account_db, system_db, monkeypatch):
    import asyncio

    from app.agent_runtime import sandbox_tools
    from app.agent_runtime.sandbox_tools import execute_platform_tool
    from app.ontology.context.domains import create_domain
    from app.ontology.context.models import OntologyPage

    domain = create_domain(account_db, "ws", name="Finance", parent_id=None, actor="u")
    account_db.commit()

    session = _runtime_session("sess-create")

    class _SessionLocal:
        def __init__(self, db):
            self._db = db

        def __call__(self):
            return self._db

        def close(self):
            pass

    monkeypatch.setattr("app.database.AccountSessionLocal", _SessionLocal(account_db))
    monkeypatch.setattr("app.database.SystemSessionLocal", _SessionLocal(system_db))
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.resolve_sandbox_workspace",
        lambda _request: "ws",
    )
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.agent_runtime_service.get_session",
        lambda sid: session if sid == session.id else None,
    )

    class _Perms:
        def can(self, *_args, **_kwargs):
            return True

    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools._runtime_guard",
        lambda *_args: (_Perms(), "owner-u", "analyst"),
    )

    result = asyncio.run(
        execute_platform_tool(
            _sandbox_request(),
            {
                "name": "ontology_create_page",
                "session_id": session.id,
                "arguments": {
                    "domain_id": domain.id,
                    "title": "Revenue rule",
                    "body": "Define net revenue.",
                },
            },
        )
    )
    assert result["status"] == "draft"
    assert result["id"]
    saved = account_db.get(OntologyPage, result["id"])
    assert saved is not None
    assert saved.title == "Revenue rule"


def test_sandbox_ontology_get_asset_info_hides_invisible_page_body(account_db, system_db, monkeypatch):
    import asyncio

    from app.agent_runtime import sandbox_tools
    from app.agent_runtime.sandbox_tools import execute_platform_tool
    from app.ontology.context.domains import create_domain
    from app.ontology.context.pages import create_page

    domain = create_domain(account_db, "ws", name="Secret", parent_id=None, actor="u")
    page = create_page(
        account_db,
        "ws",
        domain_id=domain.id,
        title="Hidden",
        description=None,
        body="SECRET BODY",
        synonyms=[],
        actor="owner-u",
    )
    account_db.commit()
    session = _runtime_session("sess-read", actor_id="stranger-u")

    class _SessionLocal:
        def __init__(self, db):
            self._db = db

        def __call__(self):
            return self._db

        def close(self):
            pass

    monkeypatch.setattr("app.database.AccountSessionLocal", _SessionLocal(account_db))
    monkeypatch.setattr("app.database.SystemSessionLocal", _SessionLocal(system_db))
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.resolve_sandbox_workspace",
        lambda _request: "ws",
    )
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.agent_runtime_service.get_session",
        lambda sid: session if sid == session.id else None,
    )

    class _Perms:
        def can(self, *_args, **_kwargs):
            return True

    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools._runtime_guard",
        lambda *_args: (_Perms(), "stranger-u", "analyst"),
    )

    result = asyncio.run(
        execute_platform_tool(
            _sandbox_request(),
            {
                "name": "ontology_get_asset_info",
                "session_id": session.id,
                "arguments": {"asset_kind": "page", "asset_id": page.id},
            },
        )
    )
    assert result["message"] == "That page is not available."
    assert "body" not in result
    assert "SECRET" not in str(result)


def _ensure_catalog_tables(account_db):
    from app.catalog.models import (
        CatalogWorkspaceBinding,
        UnifiedCatalog,
        UnifiedCatalogColumn,
        UnifiedCatalogNotebook,
        UnifiedCatalogSchema,
        UnifiedCatalogTable,
    )
    from app.database import AccountBase as CatalogBase

    CatalogBase.metadata.create_all(
        account_db.get_bind(),
        tables=[
            UnifiedCatalog.__table__,
            CatalogWorkspaceBinding.__table__,
            UnifiedCatalogSchema.__table__,
            UnifiedCatalogTable.__table__,
            UnifiedCatalogColumn.__table__,
            UnifiedCatalogNotebook.__table__,
        ],
    )


def _seed_bound_catalog_table(
    account_db, *, catalog_name: str = "visible", bind_workspace: bool = True
):
    from app.catalog.models import (
        CatalogTableType,
        CatalogWorkspaceBinding,
        UnifiedCatalog,
        UnifiedCatalogColumn,
        UnifiedCatalogSchema,
        UnifiedCatalogTable,
    )

    _ensure_catalog_tables(account_db)
    catalog = UnifiedCatalog(name=catalog_name, created_by="u", all_workspaces=False)
    account_db.add(catalog)
    account_db.flush()
    if bind_workspace:
        account_db.add(
            CatalogWorkspaceBinding(
                catalog_id=catalog.id,
                workspace_id="ws",
                privilege="READ_ONLY",
                bound_by="u",
            )
        )
    schema = UnifiedCatalogSchema(catalog_id=catalog.id, name="sch", created_by="u")
    account_db.add(schema)
    account_db.flush()
    table = UnifiedCatalogTable(
        schema_id=schema.id,
        name="rev",
        table_type=CatalogTableType.ICEBERG,
        owner="u",
        created_by="u",
        description="secret comment",
    )
    account_db.add(table)
    account_db.flush()
    account_db.add(
        UnifiedCatalogColumn(
            table_id=table.id,
            name="amount",
            data_type="double",
            ordinal=1,
        )
    )
    account_db.flush()
    return table


def _seed_bound_catalog_notebook(
    account_db, *, catalog_name: str = "visible", bind_workspace: bool = True
):
    from app.catalog.models import (
        CatalogWorkspaceBinding,
        UnifiedCatalog,
        UnifiedCatalogNotebook,
        UnifiedCatalogSchema,
    )

    _ensure_catalog_tables(account_db)
    catalog = UnifiedCatalog(name=catalog_name, created_by="u", all_workspaces=False)
    account_db.add(catalog)
    account_db.flush()
    if bind_workspace:
        account_db.add(
            CatalogWorkspaceBinding(
                catalog_id=catalog.id,
                workspace_id="ws",
                privilege="READ_ONLY",
                bound_by="u",
            )
        )
    schema = UnifiedCatalogSchema(catalog_id=catalog.id, name="sch", created_by="u")
    account_db.add(schema)
    account_db.flush()
    notebook = UnifiedCatalogNotebook(
        schema_id=schema.id,
        catalog_name=catalog_name,
        schema_name="sch",
        name="nb-secret",
        blob_path="nb/path",
        owner="u",
        created_by="u",
        updated_by="u",
    )
    account_db.add(notebook)
    account_db.flush()
    return notebook


def _patch_ontology_get_asset_info_sessions(
    monkeypatch, account_db, system_db, session, *, browse_allowed: bool
):
    class _SessionLocal:
        def __init__(self, db):
            self._db = db

        def __call__(self):
            return self._db

        def close(self):
            pass

    class _Perms:
        def can(self, *_args, **_kwargs):
            return browse_allowed

    monkeypatch.setattr("app.database.AccountSessionLocal", _SessionLocal(account_db))
    monkeypatch.setattr("app.database.SystemSessionLocal", _SessionLocal(system_db))
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools._runtime_guard",
        lambda *_args: (_Perms(), session.messages[0].actor_id, "analyst"),
    )


def test_ontology_get_asset_info_hides_table_in_unbound_catalog_when_browse_allowed(
    account_db, system_db, monkeypatch
):
    import asyncio

    from app.agent_runtime.sandbox_tools import ontology_get_asset_info_tool

    table = _seed_bound_catalog_table(
        account_db, catalog_name="other", bind_workspace=False
    )
    account_db.commit()
    session = _runtime_session("sess-tbl-other")
    _patch_ontology_get_asset_info_sessions(
        monkeypatch, account_db, system_db, session, browse_allowed=True
    )

    result = asyncio.run(
        ontology_get_asset_info_tool(
            session,
            {"asset_kind": "table", "asset_id": table.id},
        )
    )

    assert result["message"] == "That asset is not available."
    assert "columns" not in result
    assert "comment" not in result


def test_ontology_get_asset_info_hides_notebook_in_unbound_catalog_when_browse_allowed(
    account_db, system_db, monkeypatch
):
    import asyncio

    from app.agent_runtime.sandbox_tools import ontology_get_asset_info_tool

    notebook = _seed_bound_catalog_notebook(
        account_db, catalog_name="other", bind_workspace=False
    )
    account_db.commit()
    session = _runtime_session("sess-nb-other")
    _patch_ontology_get_asset_info_sessions(
        monkeypatch, account_db, system_db, session, browse_allowed=True
    )

    result = asyncio.run(
        ontology_get_asset_info_tool(
            session,
            {"asset_kind": "notebook", "asset_id": notebook.id},
        )
    )

    assert result["message"] == "That asset is not available."
    assert "name" not in result


def test_ontology_get_asset_info_hides_table_when_browse_denied(
    account_db, system_db, monkeypatch
):
    import asyncio

    from app.agent_runtime.sandbox_tools import ontology_get_asset_info_tool

    table = _seed_bound_catalog_table(account_db, catalog_name="visible")
    account_db.commit()
    session = _runtime_session("sess-tbl-deny")
    _patch_ontology_get_asset_info_sessions(
        monkeypatch, account_db, system_db, session, browse_allowed=False
    )

    result = asyncio.run(
        ontology_get_asset_info_tool(
            session,
            {"asset_kind": "table", "asset_id": table.id},
        )
    )

    assert result["message"] == "That asset is not available."
    assert "columns" not in result
    assert "comment" not in result


def test_ontology_get_asset_info_hides_notebook_when_browse_denied(
    account_db, system_db, monkeypatch
):
    import asyncio

    from app.agent_runtime.sandbox_tools import ontology_get_asset_info_tool

    notebook = _seed_bound_catalog_notebook(account_db, catalog_name="visible")
    account_db.commit()
    session = _runtime_session("sess-nb-deny")
    _patch_ontology_get_asset_info_sessions(
        monkeypatch, account_db, system_db, session, browse_allowed=False
    )

    result = asyncio.run(
        ontology_get_asset_info_tool(
            session,
            {"asset_kind": "notebook", "asset_id": notebook.id},
        )
    )

    assert result["message"] == "That asset is not available."
    assert "name" not in result


def test_sandbox_infra_cannot_call_ontology_search(system_db, monkeypatch):
    import asyncio

    from fastapi import HTTPException

    from app.agent_runtime import sandbox_tools
    from app.agent_runtime.sandbox_tools import execute_platform_tool

    session = _runtime_session("sess-infra", agent_type="infra")
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.resolve_sandbox_workspace",
        lambda _request: "ws",
    )
    monkeypatch.setattr(
        "app.agent_runtime.sandbox_tools.agent_runtime_service.get_session",
        lambda sid: session if sid == session.id else None,
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            execute_platform_tool(
                _sandbox_request(),
                {
                    "name": "ontology_search",
                    "session_id": session.id,
                    "arguments": {"question": "revenue"},
                },
            )
        )
    assert exc.value.status_code == 403
    assert "not available to Infra" in str(exc.value.detail)
