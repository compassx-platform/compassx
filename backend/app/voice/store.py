"""Append-only voice trace store. A write failure never blocks the turn."""

from __future__ import annotations

import logging

from app.voice.models import VoiceTraceStep, VoiceTurn

logger = logging.getLogger(__name__)

MODEL_STATUSES = {"skipped", "calling", "ok", "failed"}
OUTCOMES = {"started", "navigated", "opened", "asked", "refused", "failed", "completed"}


def classify(statuses: list[str], verbs: list[str]) -> tuple[str, str]:
    """Model status and the turn outcome from recorded steps and action verbs."""
    model_status = "skipped"
    for status in statuses:
        if status in MODEL_STATUSES:
            model_status = status
    verb_set = set(verbs)
    if "ask" in verb_set:
        outcome = "asked"
    elif "open" in verb_set:
        outcome = "opened"
    elif "go" in verb_set:
        outcome = "navigated"
    elif model_status == "failed":
        outcome = "failed"
    else:
        outcome = "completed"
    return model_status, outcome


def _session():
    from app.database import SystemSessionLocal

    if SystemSessionLocal is None:
        return None
    return SystemSessionLocal()


def start_turn(
    *,
    workspace_id: str,
    user_id: str,
    utterance: str,
    route: str = "",
    asset: str = "",
    model: str = "",
    model_host: str = "",
) -> int | None:
    db = _session()
    if db is None:
        return None
    try:
        row = VoiceTurn(
            workspace_id=workspace_id[:36],
            user_id=user_id[:255],
            utterance=(utterance or "")[:2000],
            route=(route or "")[:300],
            asset=(asset or "")[:500],
            model=(model or "")[:200],
            model_host=(model_host or "")[:255],
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(row.id)
    except Exception:
        db.rollback()
        logger.exception("Voice turn was not stored")
        return None
    finally:
        db.close()


def add_step(turn_id: int | None, seq: int, step: str, status: str, detail: str, model: str = "") -> None:
    if turn_id is None:
        return
    db = _session()
    if db is None:
        return
    try:
        db.add(
            VoiceTraceStep(
                turn_id=turn_id,
                seq=seq,
                step=(step or "")[:32],
                status=(status or "")[:32],
                detail=(detail or "")[:300],
                model=(model or "")[:200],
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Voice trace step was not stored")
    finally:
        db.close()


def finish_turn(turn_id: int | None, statuses: list[str], verbs: list[str], refused: bool = False) -> None:
    if turn_id is None:
        return
    model_status, outcome = classify(statuses, verbs)
    if refused:
        outcome = "refused"
    db = _session()
    if db is None:
        return
    try:
        row = db.query(VoiceTurn).filter(VoiceTurn.id == turn_id).one_or_none()
        if row is None:
            return
        row.model_status = model_status
        row.outcome = outcome
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Voice turn outcome was not stored")
    finally:
        db.close()


def list_models(workspace_id: str, user_id: str) -> list[str]:
    db = _session()
    if db is None:
        return []
    try:
        rows = (
            db.query(VoiceTurn.model)
            .filter(
                VoiceTurn.workspace_id == workspace_id,
                VoiceTurn.user_id == user_id,
                VoiceTurn.model != "",
            )
            .distinct()
            .all()
        )
        return sorted({row[0] for row in rows if row[0]})
    except Exception:
        logger.exception("Voice trace models could not be read")
        return []
    finally:
        db.close()


def list_turns(
    workspace_id: str,
    user_id: str,
    limit: int = 30,
    *,
    outcome: str = "",
    model_status: str = "",
    model: str = "",
    q: str = "",
) -> list[dict]:
    db = _session()
    if db is None:
        return []
    try:
        query = db.query(VoiceTurn).filter(VoiceTurn.workspace_id == workspace_id, VoiceTurn.user_id == user_id)
        if outcome in OUTCOMES:
            query = query.filter(VoiceTurn.outcome == outcome)
        if model_status in MODEL_STATUSES:
            query = query.filter(VoiceTurn.model_status == model_status)
        if model:
            query = query.filter(VoiceTurn.model == model[:200])
        needle = (q or "").strip()
        if needle:
            escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            query = query.filter(VoiceTurn.utterance.ilike(f"%{escaped}%", escape="\\"))
        rows = (
            query.order_by(VoiceTurn.created_at.desc(), VoiceTurn.id.desc())
            .limit(max(1, min(limit, 200)))
            .all()
        )
        if not rows:
            return []
        ids = [row.id for row in rows]
        steps = (
            db.query(VoiceTraceStep)
            .filter(VoiceTraceStep.turn_id.in_(ids))
            .order_by(VoiceTraceStep.seq.asc(), VoiceTraceStep.id.asc())
            .all()
        )
        grouped: dict[int, list[dict]] = {row.id: [] for row in rows}
        for step in steps:
            grouped.setdefault(step.turn_id, []).append(
                {
                    "seq": step.seq,
                    "step": step.step,
                    "status": step.status,
                    "detail": step.detail,
                    "model": step.model,
                }
            )
        return [
            {
                "id": row.id,
                "utterance": row.utterance,
                "route": row.route,
                "model": row.model,
                "model_host": row.model_host,
                "model_status": row.model_status,
                "outcome": row.outcome,
                "created_at": row.created_at.isoformat() if row.created_at else "",
                "steps": grouped.get(row.id, []),
            }
            for row in rows
        ]
    except Exception:
        logger.exception("Voice traces could not be read")
        return []
    finally:
        db.close()
