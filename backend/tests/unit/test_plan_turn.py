from app.agents.services.agent.request_router import plan_mode_allows, plan_mode_prompt
from app.agents.services.agent.tools.write_plan_tool import WritePlanTool


def test_plan_mode_can_research_and_save_markdown_only():
    assert plan_mode_allows("forms_get") is True
    assert plan_mode_allows("entity_fields_list") is True
    assert plan_mode_allows("write_plan") is True
    assert plan_mode_allows("entity_field_delete") is False
    assert plan_mode_allows("forms_save") is False
    assert plan_mode_allows("notebook_manager") is False


def test_plan_mode_prompt_asks_for_one_markdown_plan():
    text = plan_mode_prompt()
    assert "write_plan" in text
    assert "create_plan" not in text
    assert "mark_step" not in text


def test_write_plan_stores_markdown_and_does_not_start_work():
    saved = WritePlanTool(session_id=12).execute(
        {"name": "remove-permit-fields", "content": "# Remove two fields\n\n- Drop permit_no\n"},
        agent=None,
        db=None,
    )
    assert saved.ok is True
    assert saved.result["name"] == "remove-permit-fields"
    assert saved.result["title"] == "Remove two fields"
    assert saved.result["session_id"] == 12
    assert "steps" not in saved.result

    rejected = WritePlanTool().execute(
        {"name": "Remove Fields", "content": "# Plan"},
        agent=None,
        db=None,
    )
    assert rejected.ok is False
