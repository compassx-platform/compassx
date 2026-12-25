import pytest

from app.catalog.metric_views.yaml_validate import parse_metric_view_yaml


def test_save_requires_valid_yaml():
    parse_metric_view_yaml(
        'version: "1.1"\nsource: sales.public.orders\nfields:\n  - name: status\n    expr: status\nmeasures:\n  - name: n\n    expr: COUNT(*)\n'
    )


@pytest.mark.asyncio
async def test_draft_does_not_save():
    from app.agent_runtime.metric_view_tools import run_metric_view_tool

    result = await run_metric_view_tool(None, "draft_metric_view", {"request": "add revenue"})
    assert result["draft"] is True
