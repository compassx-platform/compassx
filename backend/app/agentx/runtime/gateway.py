"""Resolve the selected AgentX model and call AI Gateway."""

from __future__ import annotations

import asyncio
import json
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy.orm import Session

from app.agentx.errors import model_unavailable
from app.agentx.profile.application.list_models import ListModels
from app.ai_gateway.schemas.chat import (
    ChatCompletionRequest,
    ChatMessage,
    FunctionCall,
    ToolCall,
    ToolDefinition,
)
from app.ai_gateway.services.gateway_service import GatewayService

_PROVIDER_TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_UNSAFE_TOOL_CHARS = re.compile(r"[^a-zA-Z0-9_-]+")


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(lambda: asyncio.run(coro)).result()


def to_provider_tool_name(name: str | None) -> str:
    raw = str(name or "tool")
    if _PROVIDER_TOOL_NAME.fullmatch(raw):
        return raw
    safe = _UNSAFE_TOOL_CHARS.sub("_", raw).strip("_") or "tool"
    return safe[:64]


def tool_name_maps(tools: list[Any] | None) -> tuple[dict[str, str], dict[str, str]]:
    to_safe: dict[str, str] = {}
    to_original: dict[str, str] = {}
    for tool in tools or []:
        original = _tool_definition_name(tool)
        if not original:
            continue
        safe = to_provider_tool_name(original)
        to_safe[original] = safe
        to_original[safe] = original
        to_original[original] = original
    return to_safe, to_original


def from_provider_tool_name(name: str | None, to_original: dict[str, str]) -> str | None:
    if not name:
        return name
    return to_original.get(name, name)


def _tool_definition_name(tool: Any) -> str | None:
    if isinstance(tool, ToolDefinition):
        return tool.function.name
    if isinstance(tool, dict):
        function = tool.get("function") if isinstance(tool.get("function"), dict) else {}
        return function.get("name") or tool.get("name")
    return None


def _arguments_as_string(arguments: Any) -> str:
    if arguments is None:
        return "{}"
    if isinstance(arguments, str):
        return arguments
    return json.dumps(arguments)


def _as_tool_calls(raw_calls, to_safe: dict[str, str]) -> list[ToolCall] | None:
    if not raw_calls:
        return None
    converted: list[ToolCall] = []
    for index, call in enumerate(raw_calls):
        if hasattr(call, "model_dump"):
            call = call.model_dump(exclude_none=True)
        if isinstance(call, ToolCall):
            original = call.function.name
            converted.append(
                ToolCall(
                    id=call.id,
                    type=call.type,
                    function=FunctionCall(
                        name=to_safe.get(original, to_provider_tool_name(original)),
                        arguments=call.function.arguments,
                    ),
                )
            )
            continue
        if not isinstance(call, dict):
            continue
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        original = call.get("name") or function.get("name") or "tool"
        arguments = call.get("arguments")
        if arguments is None:
            arguments = function.get("arguments")
        converted.append(
            ToolCall(
                id=str(call.get("id") or f"call_{index}"),
                type="function",
                function=FunctionCall(
                    name=to_safe.get(original, to_provider_tool_name(original)),
                    arguments=_arguments_as_string(arguments),
                ),
            )
        )
    return converted or None


def _as_chat_messages(messages: list[Any], to_safe: dict[str, str]) -> list[ChatMessage]:
    converted: list[ChatMessage] = []
    for message in messages or []:
        if isinstance(message, ChatMessage):
            payload = message.model_dump(exclude_none=True)
        elif isinstance(message, dict):
            payload = dict(message)
        else:
            converted.append(ChatMessage(role="user", content=str(message)))
            continue
        name = payload.get("name")
        if name:
            name = to_safe.get(name, to_provider_tool_name(name))
        converted.append(
            ChatMessage(
                role=str(payload.get("role") or "user"),
                content=payload.get("content"),
                name=name,
                tool_calls=_as_tool_calls(payload.get("tool_calls"), to_safe),
                tool_call_id=payload.get("tool_call_id"),
            )
        )
    return converted


def _as_tool_definitions(tools: list[Any] | None, to_safe: dict[str, str]) -> list[ToolDefinition] | None:
    if not tools:
        return None
    converted: list[ToolDefinition] = []
    for tool in tools:
        if isinstance(tool, ToolDefinition):
            payload = tool.model_dump(exclude_none=True)
        elif isinstance(tool, dict):
            payload = dict(tool)
        else:
            continue
        function = dict(payload.get("function") or {})
        original = function.get("name")
        if original:
            function["name"] = to_safe.get(original, to_provider_tool_name(original))
        payload["function"] = function
        converted.append(ToolDefinition.model_validate(payload))
    return converted or None


def _normalize_tool_calls(raw_calls, to_original: dict[str, str]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for call in raw_calls or []:
        if hasattr(call, "model_dump"):
            call = call.model_dump(exclude_none=True)
        if not isinstance(call, dict):
            continue
        function = call.get("function") if isinstance(call.get("function"), dict) else {}
        name = call.get("name") or function.get("name")
        arguments = call.get("arguments")
        if arguments is None:
            arguments = function.get("arguments")
        normalized.append(
            {
                "id": call.get("id"),
                "name": from_provider_tool_name(name, to_original),
                "arguments": arguments if arguments is not None else {},
                "target": call.get("target") or "",
                "summary": call.get("summary") or "",
            }
        )
    return normalized


def require_allowed_model(account_db: Session, user: dict, model_endpoint_id) -> int:
    if model_endpoint_id is None:
        model_unavailable()
    try:
        endpoint_id = int(model_endpoint_id)
    except (TypeError, ValueError):
        model_unavailable()
    allowed = {row["id"] for row in ListModels(account_db).execute(user)}
    if endpoint_id not in allowed:
        model_unavailable()
    return endpoint_id


class AgentXGateway:
    """Production gateway: account DB plus GatewayService.chat_complete."""

    def __init__(self, account_db: Session, user: dict | None = None):
        self.account_db = account_db
        self.user = user or {}

    def complete(self, model_endpoint_id, messages, tools):
        endpoint_id = require_allowed_model(self.account_db, self.user, model_endpoint_id)
        from app.ai_gateway.models.provider import AIModelEndpoint

        endpoint = (
            self.account_db.query(AIModelEndpoint)
            .filter(AIModelEndpoint.id == endpoint_id, AIModelEndpoint.is_active == True)  # noqa: E712
            .first()
        )
        if endpoint is None:
            model_unavailable()
        to_safe, to_original = tool_name_maps(tools)
        request = ChatCompletionRequest(
            model=str(endpoint_id),
            messages=_as_chat_messages(messages, to_safe),
            tools=_as_tool_definitions(tools, to_safe),
        )
        response = _run_async(
            GatewayService.chat_complete(
                self.account_db,
                request,
                workspace_id=self.user.get("workspace_id"),
                user_id=self.user.get("id"),
                caller_type="agentx",
            )
        )
        choice = response.choices[0] if response and response.choices else None
        message = choice.message if choice else None
        content = (message.content if message else None) or ""
        tool_calls = _normalize_tool_calls(message.tool_calls if message else None, to_original)
        return {"content": content, "tool_calls": tool_calls}
