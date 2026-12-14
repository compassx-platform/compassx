"""A document goes into a catalog volume. A notebook stays unavailable unless it was granted."""

import asyncio
from datetime import datetime, timezone

from app.agents.services.agent.granted_tools import extend_with_platform_tools
from app.agents.services.agent.tool_executor import execute_tool
from app.agents.services.agent.tools.volume_files_tool import VolumeFilesTool
from app.catalog.volume_access import VolumeRef, write_text_file
from app.storage.models import FileInfo


def test_notebook_is_not_added_when_the_agent_was_not_given_it():
    granted = extend_with_platform_tools([])
    assert "notebook_manager" not in granted
    assert "python_code" not in granted
    assert "sql_warehouse" not in granted
    assert "volume_files" in granted


def test_a_granted_notebook_tool_stays_available():
    granted = extend_with_platform_tools(["notebook_manager"])
    assert "notebook_manager" in granted


def test_plan_tools_are_not_added_to_every_agent():
    granted = extend_with_platform_tools([])
    assert "create_plan" not in granted
    assert "mark_step" not in granted
    assert "write_plan" not in granted


def test_ungranted_notebook_call_is_refused():
    result = asyncio.run(
        execute_tool(
            "notebook_manager",
            {},
            agent=object(),
            db=object(),
            allowed_tool_names={"volume_files"},
        )
    )
    assert result["ok"] is False
    assert "notebook_manager" in result["error"]


def test_volume_tool_says_a_warehouse_is_not_required():
    description = VolumeFilesTool().description
    assert "SQL warehouse" in description
    assert "does not use" in description


def test_write_text_file_stores_the_document_in_the_volume(monkeypatch):
    stored: dict = {}

    class Manager:
        async def upload_file(self, **kwargs):
            stored.update(kwargs)
            return FileInfo(
                file_path="overview.md",
                file_name="overview.md",
                size_bytes=len(kwargs["data"]),
                content_type="text/markdown",
                last_modified=datetime.now(timezone.utc),
            )

    monkeypatch.setattr(
        "app.catalog.volume_access.resolve_volume",
        lambda db, volume: VolumeRef("vol-1", "main", "documents", "sample_data", None),
    )
    monkeypatch.setattr("app.catalog.volume_access.open_volume_manager", lambda db, volume_id: Manager())

    result = write_text_file(
        db=object(),
        volume="sample_data",
        file_name="overview.md",
        content="# Overview",
        uploaded_by="agent",
    )

    assert stored["data"] == b"# Overview"
    assert stored["volume_id"] == "vol-1"
    assert result["volume"] == "main.documents.sample_data"
    assert result["storage"] == "catalog_volume"
