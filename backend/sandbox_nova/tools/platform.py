"""Platform tools: HTTP to CompassX, never local DB or secrets."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from sandbox_nova.config import NovaSettings
from sandbox_nova.tools.base import NovaTool

PLATFORM_TOOL_SPECS = (
    ("file_task", "File a draft task in this session for work the person wants done later. Filing does not start the task.", {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "brief": {"type": "string"},
        },
        "required": ["title", "brief"],
    }),
    ("sql_warehouse", "Run SQL against the CompassX SQL warehouse.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
            "sql": {"type": "string"},
        },
    }),
    ("catalog", "Discover and inspect CompassX catalog objects.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
        },
    }),
    ("answer_from_data", "Answer a workspace data question from the dashboards, agents, tables, and notes the person can open. Returns the answer, the source, and any rows.", {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "The person's question, or the name of the source they picked."},
            "choice_id": {"type": "string", "description": "Set when the person picked one of the options from an earlier clarify result."},
        },
        "required": ["question"],
    }),
    ("ontology_search", "Search workspace ontology Pages and catalog snippets the caller can open. Writes a feedback row for this turn.", {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "Business term or phrase to search for."},
        },
        "required": ["question"],
    }),
    ("ontology_get_asset_info", "Read a Page body, a table's columns and comment, or a notebook name when the caller can see it.", {
        "type": "object",
        "properties": {
            "asset_kind": {"type": "string", "description": "page, table, or notebook"},
            "asset_id": {"type": "string"},
        },
        "required": ["asset_kind", "asset_id"],
    }),
    ("ontology_list_domains", "List published ontology domains plus drafts the caller can manage.", {"type": "object", "properties": {}}),
    ("ontology_create_page", "Save a draft catalog Page. Uses the workspace default catalog and schema when those names are omitted.", {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "name": {"type": "string"},
            "catalog_name": {"type": "string"},
            "schema_name": {"type": "string"},
            "description": {"type": "string"},
            "body": {"type": "string"},
            "synonyms": {"type": "array", "items": {"type": "string"}},
            "domain_id": {"type": "string", "description": "Ignored. Pages now live in the catalog."},
        },
        "required": ["title"],
    }),
    ("ontology_submit_feedback", "Record which ontology hits were cited and whether the answer was useful for this turn.", {
        "type": "object",
        "properties": {
            "cited": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string"},
                        "id": {"type": "string"},
                    },
                    "required": ["kind", "id"],
                },
            },
            "useful": {"type": "boolean"},
        },
        "required": ["cited"],
    }),
    ("search_assets", "Search CompassX assets.", {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }),
    ("list_metric_views", "List catalog metric views the person can browse.", {
        "type": "object",
        "properties": {
            "catalog": {"type": "string"},
            "schema": {"type": "string"},
        },
        "required": ["catalog", "schema"],
    }),
    ("describe_metric_view", "Describe a catalog metric view, including YAML, fields, and measures.", {
        "type": "object",
        "properties": {
            "catalog": {"type": "string"},
            "schema": {"type": "string"},
            "name": {"type": "string"},
        },
        "required": ["catalog", "schema", "name"],
    }),
    ("draft_metric_view", "Draft metric view YAML from a natural language request. Does not save.", {
        "type": "object",
        "properties": {
            "request": {"type": "string"},
            "yaml_definition": {"type": "string"},
        },
        "required": ["request"],
    }),
    ("save_metric_view", "Save metric view YAML after the person confirms.", {
        "type": "object",
        "properties": {
            "catalog": {"type": "string"},
            "schema": {"type": "string"},
            "name": {"type": "string"},
            "yaml_definition": {"type": "string"},
            "confirm": {"type": "boolean"},
        },
        "required": ["catalog", "schema", "name", "yaml_definition", "confirm"],
    }),
    ("query_metric_view", "Query a metric view with MEASURE().", {
        "type": "object",
        "properties": {
            "sql": {"type": "string"},
        },
        "required": ["sql"],
    }),
    ("catalog_editor", "Create or change catalog objects.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
        },
    }),
    ("notebook_manager", "Create, edit, and run CompassX notebooks.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
        },
    }),
    ("dashboard_manager", "Create and edit CompassX dashboards.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
        },
    }),
    ("mlflow", "Use MLflow on CompassX.", {
        "type": "object",
        "properties": {
            "operation": {"type": "string"},
            "payload": {"type": "object"},
        },
    }),
    ("rag_search", "Search attached documents and RAG indexes.", {
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    }),
    ("visualization", "Build a visualization from data.", {
        "type": "object",
        "properties": {
            "data": {"type": "object"},
            "chart_type": {"type": "string"},
        },
    }),
    ("invoke_agent", "Invoke another CompassX agent.", {
        "type": "object",
        "properties": {
            "agent_name": {"type": "string"},
            "prompt": {"type": "string"},
        },
    }),
    ("list_available_skills", "List CompassX skills.", {"type": "object", "properties": {}}),
    ("read_skill", "Read SKILL.md, or one relative file when path is set.", {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "path": {"type": "string", "description": "Relative path. Defaults to SKILL.md."},
        },
        "required": ["name"],
    }),
)

INFRA_TOOL_SPECS = (
    ("infra_status", "List CompassX platform pods or containers for this deployment, with running state, restarts, and age.", {
        "type": "object",
        "properties": {},
    }),
    ("infra_diagnose", "Explain why a CompassX platform service is not ready. Image pull, crash loop, pending, and scheduling failures are included.", {
        "type": "object",
        "properties": {
            "service": {"type": "string", "description": "Platform service name. Omit to inspect every service that is not ready."},
        },
    }),
    ("infra_logs", "Read the log of one CompassX platform service. This does not change the deployment.", {
        "type": "object",
        "properties": {
            "service": {"type": "string"},
            "tail": {"type": "integer", "description": "Lines to return, from 50 to 400."},
            "previous": {"type": "boolean", "description": "Read the last crashed container when the platform keeps one."},
        },
        "required": ["service"],
    }),
)

INFRA_TOOL_NAMES = {spec[0] for spec in INFRA_TOOL_SPECS}
PLATFORM_TOOL_NAMES = {spec[0] for spec in PLATFORM_TOOL_SPECS} | INFRA_TOOL_NAMES


class PlatformTool(NovaTool):
    def __init__(self, name: str, description: str, parameters: dict[str, Any], settings: NovaSettings) -> None:
        self.name = name
        self.description = description
        self.parameters = parameters
        self.settings = settings

    def execute(self, arguments: dict[str, Any]) -> str:
        if not self.settings.platform_url or not self.settings.gateway_key:
            return "Platform API is not configured in this sandbox."
        payload = json.dumps({
            "name": self.name,
            "arguments": arguments or {},
            "session_id": self.settings.session_id,
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.settings.platform_url}/agent-runtime/sandbox/tools",
            data=payload,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.settings.gateway_key}",
                "Content-Type": "application/json",
                "X-CompassX-Runtime-Session": self.settings.session_id,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8", errors="replace")[:8000]
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:800]
            return f"Platform tool HTTP {exc.code}: {detail}"
