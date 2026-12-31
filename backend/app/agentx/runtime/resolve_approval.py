"""Resolve a pending AgentX approval by approve or deny."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.errors import model_unavailable
from app.agentx.models import AgentXApproval, AgentXChannel, AgentXTask
from app.agentx.runtime import tools
from app.agentx.runtime.gateway import AgentXGateway
from app.agentx.runtime.turn import (
    _gateway_messages,
    _load_profile,
    _persist_message,
    continue_turn,
    pending_approval_count,
    record_tool_result,
    resolve_gateway,
)

_DECISIONS = frozenset({"approved", "denied"})
INVALID_DECISION = "Decision must be approved or denied."
NOT_PENDING = "Approval is not pending."
APPROVED_UNKNOWN = "The action was approved."


class ResolveApproval:
    def __init__(self, db: Session, gateway=None, account_db: Session | None = None):
        self.db = db
        self.gateway = gateway
        self.account_db = account_db

    def execute(self, user: dict, approval_id: str, decision: str) -> AgentXApproval:
        require_agentx_user(user)
        if decision not in _DECISIONS:
            raise HTTPException(status_code=400, detail=INVALID_DECISION)
        approval = load_owned(self.db, AgentXApproval, approval_id, user)
        if approval.status != "pending":
            raise HTTPException(status_code=400, detail=NOT_PENDING)
        task = load_owned(self.db, AgentXTask, approval.task_id, user)

        if decision == "denied":
            now = datetime.now(timezone.utc)
            approval.status = "denied"
            approval.resolved_at = now
            _mark_step(task, approval.id, "denied")
            siblings = (
                self.db.query(AgentXApproval)
                .filter(
                    AgentXApproval.task_id == task.id,
                    AgentXApproval.workspace_id == user["workspace_id"],
                    AgentXApproval.user_id == user["id"],
                    AgentXApproval.status == "pending",
                    AgentXApproval.id != approval.id,
                )
                .all()
            )
            for sibling in siblings:
                sibling.status = "denied"
                sibling.resolved_at = now
                _mark_step(task, sibling.id, "denied")
            task.status = "failed"
            self.db.commit()
            self.db.refresh(approval)
            return approval

        channel = load_owned(self.db, AgentXChannel, task.channel_id, user)
        profile = _load_profile(self.db, user, channel)
        if self.gateway is None and self.account_db is None:
            model_unavailable()
        gateway = resolve_gateway(profile, user, self.gateway, self.account_db)

        approval.status = "approved"
        approval.resolved_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(approval)
        self.db.refresh(task)

        tool_result = self._approved_tool_result(user, approval, task)
        self.db.refresh(task)
        if task.status == "failed":
            self.db.refresh(approval)
            return approval

        stored = _approval_step(task, approval.id)
        parsed = {
            "id": stored.get("tool_call_id") or f"call_{approval.id}",
            "name": approval.action,
            "arguments": _stored_arguments(task, approval),
        }
        record_tool_result(self.db, task, parsed, tool_result, approval_id=approval.id)
        _mark_step(task, approval.id, "approved")
        self.db.commit()

        if pending_approval_count(self.db, user, task.id):
            task.status = "waiting"
            self.db.commit()
            self.db.refresh(approval)
            return approval

        task.status = "active"
        self.db.commit()
        self.db.refresh(task)

        try:
            messages = _gateway_messages(self.db, user, profile, channel)
            events = list(
                continue_turn(
                    self.db,
                    user,
                    profile,
                    channel,
                    messages,
                    gateway,
                    task=task,
                    title=task.title,
                )
            )
        except HTTPException:
            raise
        except Exception as exc:
            self._record_resume_failure(user, task, approval, channel.id, str(exc))
            self.db.refresh(approval)
            return approval

        errors = [event for event in events if event.get("type") == "error"]
        if errors:
            self._record_resume_failure(user, task, approval, channel.id, errors[0].get("content") or "Resume failed.")
        self.db.refresh(approval)
        return approval

    def _approved_tool_result(self, user: dict, approval: AgentXApproval, task: AgentXTask) -> Any:
        arguments = _stored_arguments(task, approval)
        if approval.action not in tools.KNOWN_TOOLS:
            return {"ok": True, "approved": True, "action": approval.action, "content": APPROVED_UNKNOWN}
        try:
            result = tools.execute(approval.action, arguments, user=user, db=self.db)
        except Exception as exc:
            task.status = "failed"
            _append_step(
                task,
                {
                    "action": approval.action,
                    "target": approval.target,
                    "arguments": arguments,
                    "status": "failed",
                    "error": str(exc),
                    "approval_id": approval.id,
                },
            )
            _persist_message(
                self.db,
                user,
                task.channel_id,
                "system",
                str(exc),
                task_id=task.id,
                approval_id=approval.id,
            )
            self.db.commit()
            self.db.refresh(task)
            return None
        _append_step(
            task,
            {
                "action": approval.action,
                "target": approval.target,
                "arguments": arguments,
                "status": "done",
                "result": result,
                "approval_id": approval.id,
            },
        )
        self.db.commit()
        self.db.refresh(task)
        return result

    def _record_resume_failure(
        self,
        user: dict,
        task: AgentXTask,
        approval: AgentXApproval,
        channel_id: str,
        error: str,
    ) -> None:
        task.status = "failed"
        _append_step(
            task,
            {
                "kind": "resume",
                "status": "failed",
                "error": error,
                "approval_id": approval.id,
            },
        )
        _persist_message(
            self.db,
            user,
            channel_id,
            "system",
            error,
            task_id=task.id,
            approval_id=approval.id,
        )
        self.db.commit()
        self.db.refresh(task)


def _approval_step(task: AgentXTask, approval_id: str) -> dict[str, Any]:
    for step in reversed(list(task.steps or [])):
        if isinstance(step, dict) and step.get("approval_id") == approval_id and step.get("kind") == "approval":
            return step
    for step in reversed(list(task.steps or [])):
        if isinstance(step, dict) and step.get("approval_id") == approval_id:
            return step
    return {}


def _stored_arguments(task: AgentXTask, approval: AgentXApproval) -> dict[str, Any]:
    stored = _approval_step(task, approval.id).get("arguments")
    if isinstance(stored, dict):
        return stored
    return {}


def _mark_step(task: AgentXTask, approval_id: str, status: str) -> None:
    steps = []
    for step in list(task.steps or []):
        if isinstance(step, dict) and step.get("approval_id") == approval_id and step.get("kind") == "approval":
            updated = dict(step)
            updated["status"] = status
            steps.append(updated)
        else:
            steps.append(step)
    task.steps = steps


def _append_step(task: AgentXTask, step: dict[str, Any]) -> None:
    steps = list(task.steps or [])
    steps.append(step)
    task.steps = steps
