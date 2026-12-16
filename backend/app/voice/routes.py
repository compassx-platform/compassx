"""HTTP entry for one spoken CompassX turn."""

from __future__ import annotations

import json
import logging
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.services.gateway_llm import connection_from_gateway_model
from app.agents.services.llm_client import chat_stream
from app.ai_gateway.models.provider import AIModelEndpoint
from app.workspace.models import Workspace
from app.ask.service import collect_search
from app.catalog.models import UnifiedCatalogNotebook
from app.database import get_account_db, get_system_db
from app.governance.dependencies import Guard, get_guard
from app.voice import store
from app.voice.plan import Action, Trace, VoiceAsset, prompt, stream_plan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/voice", tags=["voice"])


class VoicePlanBody(BaseModel):
    text: str = ""
    route: str = ""
    asset: str = ""


class VoiceStepBody(BaseModel):
    step: str = "model"
    status: str = "skipped"
    detail: str = ""
    model: str = ""


class VoiceRecordBody(BaseModel):
    utterance: str = ""
    route: str = ""
    asset: str = ""
    steps: list[VoiceStepBody] = []
    verbs: list[str] = []
    refused: bool = False


def _clip(value: str, limit: int) -> str:
    return " ".join((value or "").split())[:limit]


def _voice_enabled(account_db: Session, workspace_id: str) -> bool:
    """Voice stays on until this workspace turns the preview off."""
    workspace = account_db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if workspace is None:
        return True
    config = workspace.storage_config if isinstance(workspace.storage_config, dict) else {}
    saved = config.get("workspace_settings") if isinstance(config, dict) else {}
    if not isinstance(saved, dict) or "voice_enabled" not in saved:
        return True
    return bool(saved.get("voice_enabled"))


def _voice_model(account_db: Session, workspace_id: str) -> tuple[str | None, str]:
    """The model named in workspace settings, or none with the reason."""
    chosen = ""
    workspace = account_db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if workspace is not None:
        config = workspace.storage_config if isinstance(workspace.storage_config, dict) else {}
        saved = config.get("workspace_settings") if isinstance(config, dict) else {}
        if isinstance(saved, dict):
            chosen = str(saved.get("voice_model") or "").strip()
    if not chosen:
        return None, "No voice model is set in workspace settings."
    row = (
        account_db.query(AIModelEndpoint)
        .filter(
            AIModelEndpoint.workspace_id == workspace_id,
            AIModelEndpoint.name == chosen,
            AIModelEndpoint.is_active.is_(True),
        )
        .first()
    )
    if row is None:
        return None, f"Workspace voice model {chosen} is not an active model."
    return row.name, "Using the voice model from workspace settings."


def load_assets(account_db: Session, system_db: Session, guard: Guard, text: str) -> list[VoiceAsset]:
    """Assets this person can browse that the utterance might name."""
    bundle = collect_search(account_db, system_db, guard, text)
    notebook_ids = [hit.id for hit in bundle.notebooks]
    paths: dict[str, str] = {}
    if notebook_ids:
        rows = (
            account_db.query(UnifiedCatalogNotebook.id, UnifiedCatalogNotebook.blob_path)
            .filter(UnifiedCatalogNotebook.id.in_(notebook_ids))
            .all()
        )
        paths = {row.id: row.blob_path or "" for row in rows}
    assets: list[VoiceAsset] = []
    for hit in bundle.dashboards:
        assets.append(VoiceAsset("dashboard", hit.id, hit.name))
    for hit in bundle.notebooks:
        assets.append(VoiceAsset("notebook", hit.id, hit.name, path=paths.get(hit.id, "")))
    for hit in bundle.tables:
        assets.append(VoiceAsset("table", hit.id, hit.name))
    for hit in bundle.agents:
        assets.append(VoiceAsset("agent", hit.id, hit.name))
    return assets


def _host(url: str) -> str:
    parsed = urlparse(url if "://" in (url or "") else f"https://{url}" if url else "")
    return parsed.netloc or ""


async def _deltas(conn, system: str, user: str, workspace_id: str):
    # FreeFall keeps a control loop on the lowest thinking setting and a short
    # reply. Voice only needs a few command lines, so the first one can run
    # before a reasoning model spends seconds thinking.
    conn.max_tokens = 120
    conn.voice_temperature = 0
    conn.voice_extra_body = {"thinking": {"type": "disabled"}}
    async for event in chat_stream(
        conn,
        [{"role": "user", "content": user}],
        system_prompt=system,
        workspace_id=workspace_id,
    ):
        if event.get("type") == "text" and event.get("delta"):
            yield event["delta"]


@router.post("/plan")
async def plan_voice(
    body: VoicePlanBody,
    account_db: Session = Depends(get_account_db),
    system_db: Session = Depends(get_system_db),
    guard: Guard = Depends(get_guard),
):
    text = _clip(body.text, 2000)
    if not text:
        raise HTTPException(status_code=400, detail="Say a command or a question.")
    if not _voice_enabled(account_db, guard.workspace_id):
        raise HTTPException(status_code=403, detail="Voice is turned off for this workspace.")
    route = _clip(body.route, 300)
    asset_name = _clip(body.asset, 200)
    assets = load_assets(account_db, system_db, guard, text)
    model_name, model_reason = _voice_model(account_db, guard.workspace_id)
    conn = None
    if model_name:
        try:
            conn = connection_from_gateway_model(model_name, guard.workspace_id)
        except Exception:
            logger.warning("Voice planner has no usable model", exc_info=True)
    system, user = prompt(text, assets, route, asset_name)
    workspace_id = guard.workspace_id

    model_label = ""
    model_detail = ""
    if conn is not None:
        model_label = (getattr(conn, "model_name", None) or model_name or "").strip()
        model_detail = f"{_host(getattr(conn, 'base_url', None) or '')}. {model_reason}".strip(" .")
    elif model_reason:
        model_detail = model_reason

    async def events():
        source = _deltas(conn, system, user, workspace_id) if conn is not None else None
        turn_id = store.start_turn(
            workspace_id=str(guard.workspace_id),
            user_id=str(guard.principal.id),
            utterance=text,
            route=route,
            asset=asset_name,
            model=model_label,
            model_host=model_detail,
        )
        seq = 0
        statuses: list[str] = []
        verbs: list[str] = []
        refused = False
        try:
            async for event in stream_plan(
                text,
                assets,
                route=route,
                asset=asset_name,
                model=model_label,
                model_detail=model_detail,
                model_text=source,
            ):
                if isinstance(event, Trace):
                    statuses.append(event.status)
                    if "does not change data" in event.detail:
                        refused = True
                    store.add_step(turn_id, seq, event.step, event.status, event.detail, event.model)
                    seq += 1
                    logger.info(
                        "voice trace turn=%s model=%s step=%s status=%s detail=%s",
                        turn_id,
                        event.model,
                        event.step,
                        event.status,
                        event.detail,
                    )
                    payload = {"type": "trace", "turn_id": turn_id, **event.public()}
                elif isinstance(event, Action):
                    verbs.append(event.verb)
                    payload = {"type": "line", "action": event.public()}
                else:
                    continue
                yield f"data: {json.dumps(payload)}\n\n"
        except Exception:
            logger.exception("Voice plan failed")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Voice could not plan that.'})}\n\n"
        finally:
            store.finish_turn(turn_id, statuses, verbs, refused=refused)
        yield f"data: {json.dumps({'type': 'end', 'turn_id': turn_id})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")


@router.post("/traces")
def record_voice_trace(
    body: VoiceRecordBody,
    account_db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    """Store a turn the browser decided locally, such as an instant navigation."""
    if not _voice_enabled(account_db, guard.workspace_id):
        raise HTTPException(status_code=403, detail="Voice is turned off for this workspace.")
    text = _clip(body.utterance, 2000)
    if not text:
        raise HTTPException(status_code=400, detail="Say a command or a question.")
    verbs = [verb for verb in body.verbs if verb in {"go", "open", "ask", "say", "done"}][:12]
    model = next((_clip(step.model, 200) for step in body.steps if step.model), "")
    turn_id = store.start_turn(
        workspace_id=str(guard.workspace_id),
        user_id=str(guard.principal.id),
        utterance=text,
        route=_clip(body.route, 300),
        asset=_clip(body.asset, 200),
        model=model,
    )
    statuses = []
    for index, step in enumerate(body.steps[:20]):
        status = _clip(step.status, 32)
        statuses.append(status)
        store.add_step(turn_id, index, _clip(step.step, 32), status, _clip(step.detail, 300), _clip(step.model, 200))
    store.finish_turn(turn_id, statuses, verbs, refused=body.refused)
    return {"id": turn_id}


@router.get("/traces")
def list_voice_traces(
    limit: int = 100,
    outcome: str = "",
    model_status: str = "",
    model: str = "",
    q: str = "",
    guard: Guard = Depends(get_guard),
):
    """Turns this person made in the current workspace, newest first."""
    workspace_id = str(guard.workspace_id)
    user_id = str(guard.principal.id)
    return {
        "turns": store.list_turns(
            workspace_id,
            user_id,
            limit,
            outcome=outcome,
            model_status=model_status,
            model=model,
            q=q,
        ),
        "models": store.list_models(workspace_id, user_id),
    }
