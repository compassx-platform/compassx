"""Learned ontology snippets: text, rank, rebuild, opens, and the rebuild interval."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import AccountBase as Base
from app.governance.privileges import Privilege
from app.ontology.models.ontology import OntologyAssetOpen, OntologyNode, OntologySnippet
from app.ontology.snippets.settings import ontology_interval_error, rebuild_interval_minutes
from app.ontology.snippets.store import AssetRecord, list_snippets, rebuild_snippets, record_open
from app.ontology.snippets.text import compose_snippet, table_structural


def _record(name, *, kind="table", described=None, structural="Table sales.t. Columns: id", opens_at=None, catalog="sales"):
    return AssetRecord(
        kind=kind,
        catalog_name=catalog,
        schema_name="public",
        asset_name=name,
        updated_at=opens_at or datetime(2026, 1, 1, tzinfo=timezone.utc),
        described=described,
        structural=structural,
    )


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(
        engine,
        tables=[OntologySnippet.__table__, OntologyAssetOpen.__table__, OntologyNode.__table__],
    )
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_described_text_wins_and_whitespace_does_not():
    body, origin = compose_snippet("  Recognized revenue.  ", "Table sales.rev. Columns: id")
    assert body == "Recognized revenue."
    assert origin == "described"

    body, origin = compose_snippet("   ", "Table sales.rev. Columns: id")
    assert origin == "structural"
    assert body == "Table sales.rev. Columns: id"

    body, origin = compose_snippet(None, "Dashboard sales.board.")
    assert origin == "structural"
    assert body == "Dashboard sales.board."


def test_table_structural_lists_twelve_columns_then_ellipsis():
    columns = [f"c{i}" for i in range(13)]
    body = table_structural("sales.public.orders", columns)
    assert body.startswith("Table sales.public.orders. Columns: ")
    assert "c11" in body
    assert "c12" not in body
    assert body.endswith("…")


def test_body_is_cut_at_2000_characters():
    body, origin = compose_snippet("x" * 2005, "unused")
    assert len(body) == 2000
    assert origin == "described"


def test_rank_orders_opens_then_freshness_then_origin_then_name(db_session):
    older = datetime(2026, 1, 1, tzinfo=timezone.utc)
    newer = older + timedelta(days=3)
    records = [
        _record("beta", described="beta note", opens_at=older),
        _record("alpha", described="alpha note", opens_at=newer),
        _record("gamma", described=None, structural="Table sales.public.gamma. Columns: id", opens_at=newer),
        _record("linked", described="linked note", opens_at=newer),
    ]
    rebuild_snippets(db_session, records)
    record_open(db_session, "table", "sales", "public", "beta")
    record_open(db_session, "table", "sales", "public", "beta")
    record_open(db_session, "table", "sales", "public", "alpha")
    db_session.add(
        OntologyNode(
            id="node-b",
            graph_id="default",
            type_id="element",
            title="Linked",
            properties={"source_asset": {"kind": "table", "catalog": "sales", "schema": "public", "name": "linked"}},
        )
    )
    db_session.add(
        OntologyNode(
            id="node-a",
            graph_id="default",
            type_id="element",
            title="Also",
            properties={"source_asset": {"kind": "table", "catalog": "sales", "schema": "public", "name": "linked"}},
        )
    )
    db_session.commit()

    rows = list_snippets(db_session, None, lambda *args: True)
    names = [row["title"] for row in rows]
    assert names == ["beta", "alpha", "gamma", "linked"]
    assert rows[0]["open_count"] == 2
    assert rows[1]["origin"] == "described"
    assert rows[2]["origin"] == "structural"
    assert rows[3]["defined_in_graph"] is True
    assert rows[3]["linked_node_id"] == "node-a"
    assert rows[0]["defined_in_graph"] is False


def test_partial_source_asset_does_not_mark_the_snippet(db_session):
    rebuild_snippets(db_session, [_record("orders", described="Orders")])
    db_session.add(
        OntologyNode(
            id="half",
            graph_id="default",
            type_id="element",
            title="Half",
            properties={"source_asset": {"kind": "table", "catalog": "sales"}},
        )
    )
    db_session.commit()
    rows = list_snippets(db_session, None, lambda *args: True)
    assert rows[0]["defined_in_graph"] is False
    assert rows[0]["linked_node_id"] is None


def test_filter_hides_assets_the_caller_cannot_open(db_session):
    rebuild_snippets(
        db_session,
        [
            _record("visible", described="ok"),
            _record("hidden_table", described="secret table"),
            _record("hidden_query", kind="query", described=None, structural="select 1"),
        ],
    )

    def can(privilege, catalog, schema, name, kind):
        if name == "hidden_table" and privilege == Privilege.BROWSE:
            return False
        if name == "hidden_query" and privilege == Privilege.SELECT:
            return False
        return True

    names = [row["title"] for row in list_snippets(db_session, None, can)]
    assert names == ["visible"]


def test_query_matches_before_the_cap(db_session):
    rebuild_snippets(
        db_session,
        [
            _record("revenue_daily", described="Recognized revenue in USD"),
            _record("orders", described="Order lines"),
        ],
    )
    rows = list_snippets(db_session, "  REVENUE ", lambda *args: True)
    assert [row["title"] for row in rows] == ["revenue_daily"]


def test_rebuild_deletes_a_gone_asset_and_keeps_going_when_one_record_raises(db_session):
    rebuild_snippets(
        db_session,
        [
            _record("keep", described="stay"),
            _record("gone", described="remove me"),
            _record("fragile", described="old"),
        ],
    )

    def build(described, structural):
        if described == "explode":
            raise RuntimeError("bad asset")
        return compose_snippet(described, structural)

    rebuild_snippets(
        db_session,
        [
            _record("keep", described="stay"),
            _record("fragile", described="explode"),
        ],
        build=build,
    )
    titles = {row.title for row in db_session.query(OntologySnippet).all()}
    assert "gone" not in titles
    assert "keep" in titles
    assert "fragile" in titles
    fragile = db_session.query(OntologySnippet).filter_by(asset_name="fragile").one()
    assert fragile.body == "old"


def test_denied_open_does_not_increment_and_allowed_open_does(db_session):
    from app.ontology.routes.ontology_routes import SnippetOpenRequest, post_open

    body = SnippetOpenRequest(
        asset_kind="table",
        catalog_name="sales",
        schema_name="public",
        asset_name="orders",
    )

    class Deny:
        def require(self, privilege, securable):
            raise HTTPException(status_code=403, detail="no")

    with pytest.raises(HTTPException) as denied:
        post_open(body, db_session, Deny())
    assert denied.value.status_code == 403
    assert db_session.query(OntologyAssetOpen).count() == 0

    class Allow:
        def require(self, privilege, securable):
            return None

    post_open(body, db_session, Allow())
    post_open(body, db_session, Allow())
    row = db_session.query(OntologyAssetOpen).one()
    assert row.open_count == 2


def test_detail_and_list_routes_do_not_record_opens():
    routes = Path(__file__).resolve().parents[2] / "app" / "catalog" / "routes.py"
    text = routes.read_text(encoding="utf-8")
    assert "record_open" not in text
    assert "ontology/opens" not in text


def test_missing_interval_is_60_and_illegal_values_are_rejected():
    assert rebuild_interval_minutes(None) == 60
    assert rebuild_interval_minutes({}) == 60
    assert rebuild_interval_minutes({"ontology": {}}) == 60
    assert rebuild_interval_minutes({"ontology": {"rebuild_interval_minutes": 90}}) == 90
    assert rebuild_interval_minutes({"ontology": {"rebuild_interval_minutes": 10}}) == 60
    assert ontology_interval_error({}) is None
    assert ontology_interval_error({"ontology": {"rebuild_interval_minutes": 60}}) is None
    assert ontology_interval_error({"ontology": {"rebuild_interval_minutes": 14}})
    assert ontology_interval_error({"ontology": {"rebuild_interval_minutes": 1441}})
    assert ontology_interval_error({"ontology": {"rebuild_interval_minutes": True}})

    existing = {"ontology": {"rebuild_interval_minutes": 60}}
    error = ontology_interval_error({"ontology": {"rebuild_interval_minutes": 14}})
    assert error
    assert existing["ontology"]["rebuild_interval_minutes"] == 60
