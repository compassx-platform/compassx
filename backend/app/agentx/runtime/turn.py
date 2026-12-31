"""In-process AgentX turn loop. Yields dict events for the caller to stream."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.errors import empty_message, missing_object, model_unavailable
from app.agentx.ids import new_id
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXMemory, AgentXMessage, AgentXProfile, AgentXTask
from app.agentx.profile.application.list_models import ListModels
from app.agentx.runtime import tools
from app.agentx.runtime.approvals import create_approval, needs_approval
from app.agentx.runtime.gateway import AgentXGateway, from_provider_tool_name, tool_name_maps

MAX_TOOL_STEPS = 4
OPEN_TASK_STATUSES = ("active", "waiting", "saved")


def run_turn(
    db: Session,
    user: dict,
    channel_id: str,
    content: str,
    gateway=None,
    account_db: Session | None = None,
    persist_user: bool = True,
) -> Iterator[dict[str, Any]]:
    require_agentx_user(user)
    text = _clean_content(content)
    channel = load_owned(db, AgentXChannel, channel_id, user)
    profile = _load_profile(db, user, channel)
    gateway = resolve_gateway(profile, user, gateway, account_db)

    if persist_user:
        user_message = _persist_message(db, user, channel.id, "user", text)
        yield {"type": "user", "id": user_message.id, "content": user_message.content}

    messages = _gateway_messages(db, user, profile, channel)
    yield from continue_turn(db, user, profile, channel, messages, gateway, title=text)


def continue_turn(
    db: Session,
    user: dict,
    profile: AgentXProfile,
    channel: AgentXChannel,
    messages: list[dict[str, Any]],
    gateway,
    task: AgentXTask | None = None,
    title: str = "AgentX turn",
) -> Iterator[dict[str, Any]]:
    tool_defs = tools.definitions()
    _, to_original = tool_name_maps(tool_defs)
    assistant_content = ""
    paused = False
    completed_without_tools = False
    created_task = False
    trace_steps: list[dict[str, Any]] = []

    for _step in range(MAX_TOOL_STEPS):
        try:
            result = gateway.complete(profile.model_endpoint_id, messages, tool_defs)
        except HTTPException:
            raise
        except Exception as exc:
            yield {"type": "error", "content": str(exc)}
            return

        payload = result if isinstance(result, dict) else {}
        assistant_content = payload.get("content") or ""
        tool_calls = payload.get("tool_calls") or []
        if not tool_calls:
            completed_without_tools = True
            break

        messages.append(_assistant_tool_message(assistant_content, tool_calls))
        ran_read = False
        paused_for_approval = False
        step_tool_results: list[dict[str, Any]] = []

        for index, call in enumerate(tool_calls):
            parsed = _parse_tool_call(call, to_original, index)
            name = parsed["name"]
            if needs_approval(name):
                if task is None:
                    task = _create_task(db, user, profile, channel, title)
                    created_task = True
                approval = create_approval(
                    db,
                    user,
                    task,
                    name or "",
                    parsed["target"],
                    parsed["summary"] or f"Approve {name or 'tool'}",
                    arguments=parsed["arguments"],
                    tool_call_id=parsed["id"],
                )
                yield {
                    "type": "approval",
                    "id": approval.id,
                    "task_id": approval.task_id,
                    "action": approval.action,
                    "target": approval.target,
                    "summary": approval.summary,
                    "status": approval.status,
                }
                paused_for_approval = True
                continue
            try:
                tool_result = tools.execute(name, parsed["arguments"], user=user, db=db)
            except Exception as exc:
                yield {"type": "error", "name": name, "content": str(exc)}
                tool_result = {"ok": False, "error": str(exc)}
                step_tool_results.append(_tool_trace(parsed, tool_result))
                messages.append(_tool_result_message(parsed, tool_result))
                ran_read = True
                continue
            yield {"type": "tool", "name": name, "arguments": parsed["arguments"], "result": tool_result}
            step_tool_results.append(_tool_trace(parsed, tool_result))
            messages.append(_tool_result_message(parsed, tool_result))
            ran_read = True

        if ran_read and task is None:
            task = _create_task(db, user, profile, channel, title)
            created_task = True

        trace_steps.append(
            {
                "content": assistant_content,
                "tool_calls": tool_calls,
                "tool_results": step_tool_results,
            }
        )
        if paused_for_approval:
            paused = True
            break
        if not ran_read:
            break

    last_trace_message = None
    if trace_steps:
        if task is None:
            task = _create_task(db, user, profile, channel, title)
            created_task = True
        for trace in trace_steps:
            last_trace_message = _persist_message(
                db,
                user,
                channel.id,
                "assistant",
                trace["content"],
                task_id=task.id,
            )
            _store_model_step(db, task, last_trace_message.id, trace)

    if paused and task is not None:
        assistant_message = last_trace_message
        if assistant_message is None:
            assistant_message = _persist_message(
                db,
                user,
                channel.id,
                "assistant",
                assistant_content,
                task_id=task.id,
            )
        yield {"type": "assistant", "id": assistant_message.id, "content": assistant_message.content}
        return

    if completed_without_tools or last_trace_message is None:
        assistant_message = _persist_message(
            db,
            user,
            channel.id,
            "assistant",
            assistant_content,
            task_id=task.id if task is not None else None,
        )
    else:
        assistant_message = last_trace_message
    if task is not None and task.status == "active":
        task.status = "done"
        db.commit()
        db.refresh(task)
    yield {"type": "assistant", "id": assistant_message.id, "content": assistant_message.content}


def resolve_gateway(profile: AgentXProfile, user: dict, gateway, account_db: Session | None):
    _require_model(profile, user, account_db, gateway)
    if gateway is None:
        if account_db is None:
            model_unavailable()
        return AgentXGateway(account_db, user)
    return gateway


def pending_approval_count(db: Session, user: dict, task_id: str) -> int:
    return (
        db.query(AgentXApproval)
        .filter(
            AgentXApproval.task_id == task_id,
            AgentXApproval.workspace_id == user["workspace_id"],
            AgentXApproval.user_id == user["id"],
            AgentXApproval.status == "pending",
        )
        .count()
    )


def _clean_content(content) -> str:
    if not isinstance(content, str):
        empty_message()
    text = content.strip()
    if not text:
        empty_message()
    return text


def _load_profile(db: Session, user: dict, channel: AgentXChannel) -> AgentXProfile:
    profile = (
        db.query(AgentXProfile)
        .filter(
            AgentXProfile.id == channel.profile_id,
            AgentXProfile.workspace_id == user["workspace_id"],
            AgentXProfile.user_id == user["id"],
        )
        .one_or_none()
    )
    if profile is None:
        missing_object("profile")
    return profile


def _require_model(profile: AgentXProfile, user: dict, account_db: Session | None, gateway) -> None:
    if profile.model_endpoint_id is None:
        model_unavailable()
    if account_db is None:
        if gateway is None or isinstance(gateway, AgentXGateway):
            model_unavailable()
        return
    allowed = {row["id"] for row in ListModels(account_db).execute(user)}
    if profile.model_endpoint_id not in allowed:
        model_unavailable()


def ordered_channel_messages(db: Session, user: dict, channel_id: str) -> list[AgentXMessage]:
    return (
        db.query(AgentXMessage)
        .filter(
            AgentXMessage.channel_id == channel_id,
            AgentXMessage.workspace_id == user["workspace_id"],
            AgentXMessage.user_id == user["id"],
        )
        .order_by(AgentXMessage.created_at.asc(), AgentXMessage.id.asc())
        .all()
    )


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _next_message_created_at(db: Session, user: dict, channel_id: str) -> datetime:
    now = datetime.now(timezone.utc)
    last = (
        db.query(AgentXMessage)
        .filter(
            AgentXMessage.channel_id == channel_id,
            AgentXMessage.workspace_id == user["workspace_id"],
            AgentXMessage.user_id == user["id"],
        )
        .order_by(AgentXMessage.created_at.desc(), AgentXMessage.id.desc())
        .first()
    )
    last_at = _as_utc(last.created_at) if last is not None else None
    if last_at is not None and now <= last_at:
        return last_at + timedelta(microseconds=1)
    return now


def _persist_message(
    db: Session,
    user: dict,
    channel_id: str,
    role: str,
    content: str,
    task_id: str | None = None,
    approval_id: str | None = None,
) -> AgentXMessage:
    message = AgentXMessage(
        id=new_id("axm"),
        workspace_id=user["workspace_id"],
        user_id=user["id"],
        channel_id=channel_id,
        role=role,
        content=content,
        task_id=task_id,
        approval_id=approval_id,
        created_at=_next_message_created_at(db, user, channel_id),
    )
    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def record_tool_result(
    db: Session,
    task: AgentXTask,
    parsed: dict[str, Any],
    result: Any,
    approval_id: str | None = None,
) -> None:
    db.refresh(task)
    steps = list(task.steps or [])
    attached = False
    tool_call_id = parsed.get("id")
    for index in range(len(steps) - 1, -1, -1):
        step = steps[index]
        if not isinstance(step, dict) or step.get("kind") != "model_step":
            continue
        call_ids = []
        for call in step.get("tool_calls") or []:
            function = call.get("function") if isinstance(call.get("function"), dict) else {}
            call_ids.append(call.get("id") or function.get("name"))
        if tool_call_id in call_ids or not call_ids:
            updated = dict(step)
            results = list(updated.get("tool_results") or [])
            results.append(_tool_trace(parsed, result, approval_id=approval_id))
            updated["tool_results"] = results
            steps[index] = updated
            attached = True
            break
    if not attached:
        steps.append(
            {
                "kind": "model_step",
                "seq": _next_model_step_seq(steps),
                "assistant_message_id": "",
                "content": "",
                "tool_calls": [
                    {
                        "id": parsed.get("id"),
                        "type": "function",
                        "function": {
                            "name": parsed.get("name"),
                            "arguments": json.dumps(parsed.get("arguments") or {}),
                        },
                    }
                ],
                "tool_results": [_tool_trace(parsed, result, approval_id=approval_id)],
            }
        )
    task.steps = steps
    db.commit()
    db.refresh(task)


def _tool_trace(parsed: dict[str, Any], result: Any, approval_id: str | None = None) -> dict[str, Any]:
    return {
        "tool_call_id": parsed.get("id") or "",
        "name": parsed.get("name") or "",
        "content": result if isinstance(result, str) else json.dumps(result),
        "approval_id": approval_id,
    }


def _store_model_step(db: Session, task: AgentXTask, assistant_message_id: str, trace: dict[str, Any]) -> None:
    db.refresh(task)
    steps = list(task.steps or [])
    steps.append(
        {
            "kind": "model_step",
            "seq": _next_model_step_seq(steps),
            "assistant_message_id": assistant_message_id,
            "content": trace.get("content") or "",
            "tool_calls": _assistant_tool_message(trace.get("content") or "", trace.get("tool_calls") or [])["tool_calls"],
            "tool_results": list(trace.get("tool_results") or []),
        }
    )
    task.steps = steps
    db.commit()
    db.refresh(task)


def _gateway_messages(db: Session, user: dict, profile: AgentXProfile, channel: AgentXChannel) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    notes = (
        db.query(AgentXMemory)
        .filter(
            AgentXMemory.profile_id == profile.id,
            AgentXMemory.workspace_id == user["workspace_id"],
            AgentXMemory.user_id == user["id"],
        )
        .order_by(AgentXMemory.created_at.asc(), AgentXMemory.id.asc())
        .all()
    )
    if notes:
        memory_text = "\n".join(note.note for note in notes if note.note)
        if memory_text:
            messages.append({"role": "system", "content": memory_text})
    open_tasks = (
        db.query(AgentXTask)
        .filter(
            AgentXTask.profile_id == profile.id,
            AgentXTask.workspace_id == user["workspace_id"],
            AgentXTask.user_id == user["id"],
            AgentXTask.status.in_(OPEN_TASK_STATUSES),
        )
        .order_by(AgentXTask.created_at.asc(), AgentXTask.id.asc())
        .all()
    )
    steps_by_message = {}
    orphan_results: list[dict[str, Any]] = []
    for task in (
        db.query(AgentXTask)
        .filter(
            AgentXTask.profile_id == profile.id,
            AgentXTask.channel_id == channel.id,
            AgentXTask.workspace_id == user["workspace_id"],
            AgentXTask.user_id == user["id"],
        )
        .all()
    ):
        for step in task.steps or []:
            if not isinstance(step, dict) or step.get("kind") != "model_step":
                continue
            message_id = step.get("assistant_message_id")
            if message_id:
                steps_by_message[message_id] = step
            else:
                orphan_results.extend(step.get("tool_results") or [])
    if open_tasks:
        task_lines = [f"{task.status}: {task.title}" for task in open_tasks]
        messages.append({"role": "system", "content": "Open tasks:\n" + "\n".join(task_lines)})
    history = ordered_channel_messages(db, user, channel.id)
    history.sort(key=lambda row: _history_sort_key(row, steps_by_message))
    for row in history:
        if row.role == "tool":
            continue
        step = steps_by_message.get(row.id)
        if row.role == "assistant" and step is not None:
            messages.append(
                {
                    "role": "assistant",
                    "content": step.get("content") or row.content or None,
                    "tool_calls": step.get("tool_calls") or [],
                }
            )
            for result in step.get("tool_results") or []:
                messages.append(_reconstructed_tool_message(result))
            continue
        messages.append({"role": row.role, "content": row.content})
    for result in orphan_results:
        messages.append(_reconstructed_tool_message(result))
    return messages


def _next_model_step_seq(steps: list[Any]) -> int:
    seqs = [step.get("seq") for step in steps if isinstance(step, dict) and step.get("kind") == "model_step" and isinstance(step.get("seq"), int)]
    return (max(seqs) + 1) if seqs else 0


def _history_sort_key(row: AgentXMessage, steps_by_message: dict[str, dict[str, Any]]):
    step = steps_by_message.get(row.id)
    seq = step.get("seq") if step and isinstance(step.get("seq"), int) else 10**9
    created = _as_utc(row.created_at)
    created_key = created.isoformat() if created is not None else ""
    return (created_key, seq, row.id)


def _reconstructed_tool_message(result: dict[str, Any]) -> dict[str, Any]:
    content = result.get("content")
    return {
        "role": "tool",
        "tool_call_id": result.get("tool_call_id") or "",
        "name": result.get("name") or "",
        "content": content if isinstance(content, str) else json.dumps(content or {}),
    }


def _create_task(db: Session, user: dict, profile: AgentXProfile, channel: AgentXChannel, title: str) -> AgentXTask:
    task = AgentXTask(
        id=new_id("axt"),
        workspace_id=user["workspace_id"],
        user_id=user["id"],
        profile_id=profile.id,
        channel_id=channel.id,
        title=(title or "AgentX turn")[:255],
        status="active",
        steps=[],
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def _assistant_tool_message(content: str, tool_calls: list[Any]) -> dict[str, Any]:
    serialized = []
    for index, call in enumerate(tool_calls):
        parsed = call.model_dump(exclude_none=True) if hasattr(call, "model_dump") else call
        if not isinstance(parsed, dict):
            continue
        function = parsed.get("function") if isinstance(parsed.get("function"), dict) else {}
        name = parsed.get("name") or function.get("name")
        arguments = parsed.get("arguments")
        if arguments is None:
            arguments = function.get("arguments")
        serialized.append(
            {
                "id": parsed.get("id") or f"call_{index}",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments or {}),
                },
            }
        )
    return {"role": "assistant", "content": content or None, "tool_calls": serialized}


def _tool_result_message(parsed: dict[str, Any], result: Any) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": parsed["id"],
        "name": parsed["name"],
        "content": result if isinstance(result, str) else json.dumps(result),
    }


def _parse_tool_call(call, to_original: dict[str, str], index: int) -> dict[str, Any]:
    if hasattr(call, "model_dump"):
        call = call.model_dump(exclude_none=True)
    if not isinstance(call, dict):
        return {"id": f"call_{index}", "name": None, "arguments": {}, "target": "", "summary": ""}
    function = call.get("function") if isinstance(call.get("function"), dict) else {}
    raw_name = call.get("name") or function.get("name")
    name = from_provider_tool_name(raw_name, to_original)
    arguments = call.get("arguments")
    if arguments is None:
        arguments = function.get("arguments")
    arguments = _coerce_arguments(arguments)
    target = call.get("target") or _target_from_arguments(arguments)
    summary = call.get("summary") or ""
    return {
        "id": str(call.get("id") or f"call_{index}"),
        "name": name,
        "arguments": arguments,
        "target": str(target or ""),
        "summary": str(summary or ""),
    }


def _coerce_arguments(arguments):
    if arguments is None:
        return {}
    if isinstance(arguments, dict):
        return arguments
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments)
        except json.JSONDecodeError:
            return {"value": arguments}
        return parsed if isinstance(parsed, dict) else {"value": parsed}
    return {"value": arguments}


def _target_from_arguments(arguments: dict) -> str:
    for key in ("id", "name", "target", "path"):
        value = arguments.get(key)
        if value:
            return str(value)
    return ""
