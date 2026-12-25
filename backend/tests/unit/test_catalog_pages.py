from app.catalog.pages.service import (
    PageError,
    create_page,
    page_visible_to,
    publish_page,
    slug_from_title,
)
from app.catalog.models import UnifiedCatalog, UnifiedCatalogSchema
from app.governance.privileges import APPLICABLE_PRIVILEGES, Privilege, SecurableType
from app.governance.securable import Securable


def test_page_is_catalog_path_securable():
    assert SecurableType.PAGE.value == "page"
    assert APPLICABLE_PRIVILEGES[SecurableType.PAGE] == frozenset({
        Privilege.BROWSE, Privilege.EDIT, Privilege.MANAGE,
    })
    securable = Securable.page("sales", "public", "revenue_rules")
    assert securable.asset == "revenue_rules"
    parsed = Securable.parse("page", "sales.public.revenue_rules")
    assert parsed.catalog == "sales"
    assert parsed.schema == "public"


def test_slug_from_title_makes_catalog_name():
    assert slug_from_title("Revenue Rules") == "Revenue_Rules"
    assert slug_from_title("123 notes").startswith("page_")


def _seed_schema(db):
    catalog = UnifiedCatalog(name="main", created_by="u")
    db.add(catalog)
    db.flush()
    db.add(UnifiedCatalogSchema(catalog_id=catalog.id, name="default", created_by="u"))
    db.flush()


def test_create_publish_and_visibility(db):
    from app.catalog.models import UnifiedCatalog as Catalog
    from app.database import AccountBase

    AccountBase.metadata.create_all(
        db.get_bind(),
        tables=[Catalog.__table__, UnifiedCatalogSchema.__table__],
    )
    _seed_schema(db)
    page = create_page(
        db,
        catalog_name="main",
        schema_name="default",
        name="revenue_rules",
        title="Revenue rules",
        description="How revenue is counted",
        body="Net revenue excludes tax.",
        synonyms=["net revenue"],
        owner="owner-u",
    )
    assert page.status == "draft"
    assert page_visible_to(page, user_id="owner-u", can_browse=False, can_edit=False)
    assert not page_visible_to(page, user_id="other", can_browse=True, can_edit=False)
    publish_page(db, page)
    assert page.status == "published"
    assert page_visible_to(page, user_id="other", can_browse=True, can_edit=False)
    assert not page_visible_to(page, user_id="other", can_browse=False, can_edit=False)


def test_create_page_rejects_long_body(db):
    from app.catalog.models import UnifiedCatalog as Catalog
    from app.database import AccountBase

    AccountBase.metadata.create_all(
        db.get_bind(),
        tables=[Catalog.__table__, UnifiedCatalogSchema.__table__],
    )
    _seed_schema(db)
    try:
        create_page(
            db,
            catalog_name="main",
            schema_name="default",
            name="too_long",
            title="Too long",
            description=None,
            body="x" * 100_001,
            synonyms=[],
            owner="u",
        )
        assert False, "expected PageError"
    except PageError as exc:
        assert "100000" in str(exc)
