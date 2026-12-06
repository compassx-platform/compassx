from app.agents.schemas.agent_manifest import AgentManifest, BaseProfile
from app.agents.services.agent.plan_service import PlanService
from app.agents.services.agent.request_router import (
    RequestRouter,
    planning_instruction,
    tool_allowed_before_plan,
)
from app.agents.services.agent.tools.plan_tools import MarkStepTool


def test_multi_stage_build_gets_a_plan_instruction():
    build = AgentManifest.default_for_profile(BaseProfile.BUILD_AGENT)
    category = RequestRouter().classify_request(
        "Build a medallion pipeline with notebooks",
        agent_manifest=build,
    )
    assert category == "multi_stage_build"
    text = planning_instruction(category)
    assert "create_plan" in text
    assert "Stop after create_plan" in text
    assert planning_instruction("single_action") == ""


def test_writes_wait_until_a_plan_exists():
    assert tool_allowed_before_plan("create_plan") is True
    assert tool_allowed_before_plan("sql_warehouse") is True
    assert tool_allowed_before_plan("list_catalogs") is True
    assert tool_allowed_before_plan("notebook_manager") is False
    assert tool_allowed_before_plan("python_code") is False


def test_a_plan_cannot_be_marked_done_before_it_is_accepted(tmp_path, monkeypatch):
    service = PlanService(storage_dir=str(tmp_path))
    monkeypatch.setattr(
        "app.agents.services.agent.tools.plan_tools.PlanService",
        lambda: service,
    )
    plan = service.create_plan(
        agent_id="7",
        goal="Build a notebook",
        steps=[{"description": "Write the notebook", "verification": "The notebook runs"}],
    )
    result = MarkStepTool().execute(
        {"plan_id": plan.plan_id, "step_id": 1, "status": "done"},
        agent=None,
        db=None,
    )
    assert result.ok is False
    assert "accept" in result.error.lower()
    assert service.get_plan(plan.plan_id).steps[0].status.value == "pending"

    service.approve_plan(plan.plan_id)
    done = MarkStepTool().execute(
        {"plan_id": plan.plan_id, "step_id": 1, "status": "done", "result": {"ran": True}},
        agent=None,
        db=None,
    )
    assert done.ok is True
    assert service.get_plan(plan.plan_id).steps[0].status.value == "done"
