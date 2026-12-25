from app.governance.privileges import APPLICABLE_PRIVILEGES, Privilege, SecurableType
from app.governance.securable import Securable


def test_metric_view_is_catalog_path_securable():
    assert SecurableType.METRIC_VIEW.value == "metric_view"
    assert APPLICABLE_PRIVILEGES[SecurableType.METRIC_VIEW] == frozenset({
        Privilege.BROWSE, Privilege.SELECT, Privilege.EDIT, Privilege.MANAGE,
    })
    securable = Securable.metric_view("sales", "public", "orders_kpis")
    assert securable.asset == "orders_kpis"
    parsed = Securable.parse("metric_view", "sales.public.orders_kpis")
    assert parsed.catalog == "sales"
    assert parsed.schema == "public"
