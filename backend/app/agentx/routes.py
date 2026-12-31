"""HTTP handlers for the AgentX assistant. Each route forwards to one application function."""

from __future__ import annotations

import json
import logging
import threading
from queue import Queue

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.approvals.application.list_approvals import ListApprovals
from app.agentx.briefs.application.list_briefs import ListBriefs
from app.agentx.channels.application.create_channel import CreateChannel
from app.agentx.channels.application.list_channels import ListChannels
from app.agentx.channels.application.list_messages import ListMessages
from app.agentx.connectors import call_connector
from app.agentx.memory.application.list_memory import ListMemory
from app.agentx.profile.application.get_profile import GetProfile
from app.agentx.profile.application.list_models import ListModels, default_model_endpoint_id
from app.agentx.profile.application.patch_profile import PatchProfile
from app.agentx.routines.application.create_routine import CreateRoutine
from app.agentx.routines.application.delete_routine import DeleteRoutine
from app.agentx.routines.application.list_routines import ListRoutines
from app.agentx.routines.application.patch_routine import PatchRoutine
from app.agentx.runtime.gateway import AgentXGateway
from app.agentx.runtime.resolve_approval import ResolveApproval
from app.agentx.runtime.turn import run_turn
from app.agentx.schemas import (
    ApprovalOut,
    BriefOut,
    ChannelCreate,
    ChannelOut,
    MemoryOut,
    MessageCreate,
    MessageOut,
    ModelOut,
    ProfileOut,
    ProfilePatch,
    RoutineCreate,
    RoutineOut,
    RoutinePatch,
    TaskCreate,
    TaskOut,
    TaskPatch,
)
from app.agentx.tasks.application.create_task import CreateTask
from app.agentx.tasks.application.list_tasks import ListTasks
from app.agentx.tasks.application.patch_task import PatchTask
from app.database import get_account_db, get_system_db
from app.dependencies import get_current_user

logger = logging.getLogger("app.agentx.routes")

router = APIRouter(prefix="/api/v1/agentx", tags=["agentx"])

_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
_STREAM_DONE = object()


def open_system_session() -> Session:
    """Open a dedicated system session for a streamed turn."""
    from app.database import SystemSessionLocal

    if SystemSessionLocal is None:
        raise RuntimeError("System database is unavailable.")
    return SystemSessionLocal()


def open_account_session() -> Session:
    """Open a dedicated account session for a streamed turn."""
    from app.database import AccountSessionLocal

    if AccountSessionLocal is None:
        raise RuntimeError("Account database is unavailable.")
    return AccountSessionLocal()


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, default=str)}\n\n"


def _error_event(exc: BaseException) -> dict:
    if isinstance(exc, HTTPException):
        return {"type": "error", "content": exc.detail, "status": exc.status_code}
    return {"type": "error", "content": str(exc)}


def _default_model_id(account_db: Session, user: dict) -> int | None:
    return default_model_endpoint_id(account_db, user)


@router.get("/profile", response_model=ProfileOut)
def get_profile(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return GetProfile(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.patch("/profile", response_model=ProfileOut)
def patch_profile(
    body: ProfilePatch,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return PatchProfile(db, account_db).execute(user, **body.model_dump(exclude_unset=True))


@router.get("/models", response_model=list[ModelOut])
def list_models(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListModels(account_db).execute(user)


@router.get("/channels", response_model=list[ChannelOut])
def list_channels(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListChannels(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.post("/channels", response_model=ChannelOut)
def create_channel(
    body: ChannelCreate,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return CreateChannel(db).execute(
        user,
        body.name,
        default_model_endpoint_id=_default_model_id(account_db, user),
    )


@router.get("/channels/{channel_id}/messages", response_model=list[MessageOut])
def list_channel_messages(
    channel_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
):
    require_agentx_user(user)
    return ListMessages(db).execute(user, channel_id)


@router.post("/channels/{channel_id}/messages")
def post_channel_message(
    channel_id: str,
    body: MessageCreate,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    """Stream a turn as SSE.

    The turn runs on one worker thread with dedicated sessions. Request-scoped
    sessions stay on the request thread and are not used after this handler
    returns. If the client disconnects, the worker keeps running so completed
    writes already persisted by the turn are kept.
    """
    require_agentx_user(user)
    turn_user = dict(user)
    content = body.content
    events: Queue = Queue()
    first_ready = threading.Event()
    first_state: dict = {}

    def work():
        system_db = None
        turn_account_db = None
        started = False
        try:
            system_db = open_system_session()
            turn_account_db = open_account_session()
            gateway = AgentXGateway(turn_account_db, turn_user)
            iterator = iter(
                run_turn(
                    system_db,
                    turn_user,
                    channel_id,
                    content,
                    gateway=gateway,
                    account_db=turn_account_db,
                )
            )
            try:
                first = next(iterator)
            except StopIteration:
                first_state["empty"] = True
                return
            except Exception as exc:
                first_state["error"] = exc
                return
            first_state["event"] = first
            started = True
            first_ready.set()
            events.put(first)
            try:
                for event in iterator:
                    events.put(event)
            except Exception as exc:
                logger.exception("AgentX turn failed after streaming started")
                events.put(_error_event(exc))
        except Exception as exc:
            if not started:
                first_state["error"] = exc
            else:
                logger.exception("AgentX turn failed after streaming started")
                events.put(_error_event(exc))
        finally:
            if system_db is not None:
                system_db.close()
            if turn_account_db is not None:
                turn_account_db.close()
            if started or first_state.get("empty"):
                events.put(_STREAM_DONE)
            first_ready.set()

    worker = threading.Thread(target=work, name="agentx-turn", daemon=False)
    worker.start()
    first_ready.wait()
    error = first_state.get("error")
    if error is not None:
        worker.join(timeout=5)
        raise error

    def generate():
        try:
            while True:
                event = events.get()
                if event is _STREAM_DONE:
                    break
                try:
                    yield _sse(event)
                except Exception as exc:
                    yield _sse(_error_event(exc))
        except GeneratorExit:
            logger.info(
                "Client disconnected from AgentX channel %s; turn continues in background",
                channel_id,
            )
            raise

    return StreamingResponse(generate(), media_type="text/event-stream", headers=_SSE_HEADERS)


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListTasks(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.post("/tasks", response_model=TaskOut)
def create_task(
    body: TaskCreate,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return CreateTask(db).execute(
        user,
        title=body.title,
        channel_id=body.channel_id,
        status=body.status,
        steps=body.steps,
        default_model_endpoint_id=_default_model_id(account_db, user),
    )


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def patch_task(
    task_id: str,
    body: TaskPatch,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
):
    require_agentx_user(user)
    return PatchTask(db).execute(user, task_id, **body.model_dump(exclude_unset=True))


@router.get("/approvals", response_model=list[ApprovalOut])
def list_approvals(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListApprovals(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalOut)
def approve_approval(
    approval_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    gateway = AgentXGateway(account_db, user)
    return ResolveApproval(db, gateway=gateway, account_db=account_db).execute(user, approval_id, "approved")


@router.post("/approvals/{approval_id}/deny", response_model=ApprovalOut)
def deny_approval(
    approval_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    gateway = AgentXGateway(account_db, user)
    return ResolveApproval(db, gateway=gateway, account_db=account_db).execute(user, approval_id, "denied")


@router.get("/briefs", response_model=list[BriefOut])
def list_briefs(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListBriefs(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.get("/routines", response_model=list[RoutineOut])
def list_routines(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListRoutines(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.post("/routines", response_model=RoutineOut)
def create_routine(
    body: RoutineCreate,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return CreateRoutine(db).execute(
        user,
        title=body.title,
        instruction=body.instruction,
        schedule=body.schedule,
        channel_id=body.channel_id,
        enabled=body.enabled,
        default_model_endpoint_id=_default_model_id(account_db, user),
    )


@router.patch("/routines/{routine_id}", response_model=RoutineOut)
def patch_routine(
    routine_id: str,
    body: RoutinePatch,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
):
    require_agentx_user(user)
    return PatchRoutine(db).execute(user, routine_id, **body.model_dump(exclude_unset=True))


@router.delete("/routines/{routine_id}", status_code=204)
def delete_routine(
    routine_id: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
):
    require_agentx_user(user)
    DeleteRoutine(db).execute(user, routine_id)
    return Response(status_code=204)


@router.get("/memory", response_model=list[MemoryOut])
def list_memory(
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
    account_db: Session = Depends(get_account_db),
):
    require_agentx_user(user)
    return ListMemory(db).execute(user, default_model_endpoint_id=_default_model_id(account_db, user))


@router.post("/connectors/{connector_id}/{method}")
def call_agentx_connector(
    connector_id: str,
    method: str,
    user: dict = Depends(get_current_user),
    db: Session = Depends(get_system_db),
):
    require_agentx_user(user)
    return call_connector(connector_id, method, user=user)
