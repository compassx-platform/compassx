"""Agent tool for files in a catalog volume."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.agents.services.agent.tools.base_tool import BaseTool, ToolResult
from app.catalog.volume_access import list_volume_files, list_volumes, read_text_file, write_text_file
from app.models.agents import Agent

logger = logging.getLogger(__name__)


class VolumeFilesTool(BaseTool):
    key = "volume_files"
    name = "Volume Files"
    description = (
        "Store and read files in a catalog volume. A volume is a folder of files. "
        "The Documents screen is a catalog volume, such as sample_data. "
        "Use write_text_file to put a markdown or text document there. "
        "This writes the file directly. It does not use the SQL warehouse, a notebook, or a table. "
        "A stopped warehouse does not block it."
    )
    is_async = False
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["list_volumes", "list_files", "write_text_file", "read_text_file"],
                "description": "What to do with the volume.",
            },
            "payload": {
                "type": "object",
                "description": "Operation arguments.",
                "properties": {
                    "volume": {
                        "type": "string",
                        "description": "Volume name, such as sample_data, or catalog.schema.volume.",
                    },
                    "name": {
                        "type": "string",
                        "description": "Optional name filter for list_volumes.",
                    },
                    "file_name": {
                        "type": "string",
                        "description": "File name for write_text_file, such as overview.md.",
                    },
                    "file_path": {
                        "type": "string",
                        "description": "Path inside the volume for read_text_file.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Full text or markdown to store with write_text_file.",
                    },
                    "sub_path": {
                        "type": "string",
                        "description": "Optional folder inside the volume. Leave empty to store at the volume root.",
                    },
                },
            },
        },
        "required": ["operation"],
        "additionalProperties": False,
    }

    def execute(self, args: dict[str, Any], agent: Agent, db: Session) -> ToolResult:
        operation = str(args.get("operation") or "")
        payload = args.get("payload") or {}
        if not isinstance(payload, dict):
            return ToolResult(ok=False, error="payload must be an object")

        from app.database import AccountSessionLocal

        account_db = AccountSessionLocal()
        try:
            if operation == "list_volumes":
                volumes = list_volumes(account_db, payload.get("name") or payload.get("volume"))
                return ToolResult(
                    ok=True,
                    result={
                        "volumes": [
                            {
                                "volume": item.full_name,
                                "name": item.name,
                                "description": item.description,
                            }
                            for item in volumes
                        ]
                    },
                )
            if operation == "list_files":
                return ToolResult(ok=True, result=list_volume_files(account_db, str(payload.get("volume") or "")))
            if operation == "write_text_file":
                stored = write_text_file(
                    account_db,
                    volume=str(payload.get("volume") or ""),
                    file_name=str(payload.get("file_name") or ""),
                    content=str(payload.get("content") or ""),
                    sub_path=str(payload.get("sub_path") or ""),
                    uploaded_by=getattr(agent, "created_by", None) or "agent",
                )
                return ToolResult(ok=True, result=stored)
            if operation == "read_text_file":
                return ToolResult(
                    ok=True,
                    result=read_text_file(
                        account_db,
                        volume=str(payload.get("volume") or ""),
                        file_path=str(payload.get("file_path") or ""),
                    ),
                )
            return ToolResult(
                ok=False,
                error="Unsupported volume_files operation. Use list_volumes, list_files, write_text_file, or read_text_file.",
            )
        except Exception as exc:
            logger.warning("volume_files %s failed: %s", operation, exc)
            return ToolResult(ok=False, error=str(exc))
        finally:
            account_db.close()
