"""Background AgentX worker for morning briefs, check-ins, and routines."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.agentx import signals as signals_mod
from app.agentx.access import ELIGIBLE_ROLES
from app.agentx.ids import new_id
from app.agentx.models import AgentXBrief, AgentXChannel, AgentXMessage, AgentXProfile, AgentXRoutine
from app.agentx.routines.schedule import next_run_at
from app.agentx.runtime.turn import ordered_channel_messages, run_turn

logger = logging.getLogger("app.agentx.worker")

TICK_SECONDS = 60
ROUTINE_FAILURE_PREFIX = "Routine failed"
ROUTINE_SUCCESS_PREFIX = "Routine succeeded"
DEFAULT_ROUTINE_RETRY_MINUTES = 15
_worker_task: asyncio.Task | None = None


def due_profiles(profiles, now: datetime, briefs=None) -> list:
    due = []
    for profile in profiles:
        if due_kinds(profile, now, briefs):
            due.append(profile)
    return due


def due_kinds(profile, now: datetime, briefs=None) -> list[str]:
    if getattr(profile, "paused", False):
        return []
    profile_briefs = _briefs_for(profile, briefs)
    kinds: list[str] = []
    if _morning_due(profile, now, profile_briefs):
        kinds.append("morning")
    if _check_in_due(profile, now, profile_briefs):
        kinds.append("check_in")
    return kinds


def run_due_brief(db: Session, user: dict, kind: str = "morning") -> AgentXBrief:
    profile = _load_profile(db, user)
    try:
        collected = signals_mod.collect_signals(db, user)
        body = _format_brief(kind, collected)
        brief = _write_brief(db, user, profile, kind, "ready", body)
        _write_system_message(db, user, profile, body)
        db.commit()
        db.refresh(brief)
        return brief
    except Exception as exc:
        logger.exception("AgentX %s brief failed for user %s", kind, user.get("id"))
        try:
            db.rollback()
        except Exception:
            pass
        brief = _write_brief(db, user, profile, kind, "failed", str(exc))
        db.commit()
        db.refresh(brief)
        return brief


def tick(
    db: Session | None = None,
    now: datetime | None = None,
    gateway=None,
    account_db: Session | None = None,
) -> None:
    owned = False
    owned_account = False
    session = db
    account_session = account_db
    try:
        if session is None:
            session = _open_session()
            owned = session is not None
        if session is None:
            return
        current = now or datetime.now(timezone.utc)
        if account_session is None:
            account_session = _account_session()
            owned_account = account_session is not None
        profiles = session.query(AgentXProfile).all()
        briefs = session.query(AgentXBrief).all()
        for profile in due_profiles(profiles, current, briefs):
            user = _user_for_profile(profile, system_db=session, account_db=account_session)
            if user is None:
                continue
            profile_briefs = [brief for brief in briefs if brief.profile_id == profile.id]
            for kind in due_kinds(profile, current, profile_briefs):
                run_due_brief(session, user, kind=kind)
        _run_due_routines(session, current, gateway=gateway, account_db=account_session)
    except Exception:
        logger.exception("AgentX worker tick failed")
    finally:
        if owned_account and account_session is not None:
            try:
                account_session.close()
            except Exception:
                pass
        if owned and session is not None:
            session.close()


def _run_due_routines(db: Session, now: datetime, gateway=None, account_db: Session | None = None) -> None:
    routines = _load_routines(db)
    if not routines:
        return
    profiles = {profile.id: profile for profile in db.query(AgentXProfile).all()}
    current = _as_utc(now) or datetime.now(timezone.utc)
    for routine in routines:
        if not getattr(routine, "enabled", False):
            continue
        profile = profiles.get(routine.profile_id)
        if profile is None or getattr(profile, "paused", False):
            continue
        due_at = _as_utc(getattr(routine, "next_run_at", None))
        if due_at is None or due_at > current:
            continue
        user = _user_for_profile(profile, system_db=db, account_db=account_db)
        if user is None:
            continue
        run_due_routine(db, routine, profile, current, gateway=gateway, account_db=account_db, user=user)


def run_due_routine(
    db: Session,
    routine: AgentXRoutine,
    profile: AgentXProfile,
    now: datetime,
    gateway=None,
    account_db: Session | None = None,
    user: dict | None = None,
) -> None:
    user = user or _user_for_profile(profile, system_db=db, account_db=account_db)
    if user is None:
        return
    channel_id = _routine_channel_id(db, user, profile, routine)
    turn_account_db = None if gateway is not None else account_db
    failed = False
    error_text = "Routine failed."
    retrying = bool(channel_id) and _open_routine_failure(db, user, channel_id, routine.id)
    persist_user = not (
        retrying and channel_id and _instruction_already_posted(db, user, channel_id, routine.instruction)
    )
    try:
        if channel_id is None:
            failed = True
            error_text = "Routine channel is missing."
        else:
            events = list(
                run_turn(
                    db,
                    user,
                    channel_id,
                    routine.instruction,
                    gateway=gateway,
                    account_db=turn_account_db,
                    persist_user=persist_user,
                )
            )
            assistant_persisted = any(
                isinstance(event, dict) and event.get("type") == "assistant" for event in events
            )
            errors = [event for event in events if isinstance(event, dict) and event.get("type") == "error"]
            if errors and not assistant_persisted:
                failed = True
                error_text = str(errors[0].get("content") or error_text)
    except Exception as exc:
        failed = True
        error_text = str(exc) or error_text
        logger.exception("AgentX routine %s failed for user %s", routine.id, user.get("id"))
        try:
            db.rollback()
        except Exception:
            pass
        routine = db.query(AgentXRoutine).filter_by(id=routine.id).one_or_none() or routine
        retrying = bool(channel_id) and _open_routine_failure(db, user, channel_id, routine.id)
    if failed:
        _record_routine_failure(db, user, profile, routine, channel_id, error_text, now, post_message=not retrying)
        return
    try:
        next_at = next_run_at(routine.schedule, now, getattr(profile, "timezone", None))
    except Exception:
        logger.exception("AgentX routine %s could not compute the next run", routine.id)
        _record_routine_failure(
            db, user, profile, routine, channel_id, "Routine schedule is invalid.", now, post_message=not retrying
        )
        return
    if retrying and channel_id:
        _record_routine_success(db, user, channel_id, routine)
    routine.last_run_at = now
    routine.next_run_at = next_at
    db.add(routine)
    db.commit()


def _record_routine_failure(
    db: Session,
    user: dict,
    profile: AgentXProfile,
    routine: AgentXRoutine,
    channel_id: str | None,
    error_text: str,
    now: datetime,
    post_message: bool = True,
) -> None:
    target_channel = channel_id
    if target_channel is None:
        main = (
            db.query(AgentXChannel)
            .filter(
                AgentXChannel.profile_id == profile.id,
                AgentXChannel.kind == "main",
                AgentXChannel.workspace_id == user["workspace_id"],
                AgentXChannel.user_id == user["id"],
            )
            .one_or_none()
        )
        target_channel = None if main is None else main.id
    if post_message and target_channel is not None and not _open_routine_failure(db, user, target_channel, routine.id):
        db.add(
            AgentXMessage(
                id=new_id("axm"),
                workspace_id=user["workspace_id"],
                user_id=user["id"],
                channel_id=target_channel,
                role="system",
                content=f"{ROUTINE_FAILURE_PREFIX} [{routine.id}]: {error_text}",
            )
        )
    routine.next_run_at = now + timedelta(minutes=_routine_retry_minutes(profile))
    db.add(routine)
    db.commit()


def _record_routine_success(db: Session, user: dict, channel_id: str, routine: AgentXRoutine) -> None:
    db.add(
        AgentXMessage(
            id=new_id("axm"),
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            channel_id=channel_id,
            role="system",
            content=f"{ROUTINE_SUCCESS_PREFIX} [{routine.id}].",
        )
    )


def _routine_retry_minutes(profile) -> int:
    value = getattr(profile, "check_in_interval_minutes", None)
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return DEFAULT_ROUTINE_RETRY_MINUTES
    if minutes < 1:
        return DEFAULT_ROUTINE_RETRY_MINUTES
    return minutes


def _failure_marker(routine_id: str) -> str:
    return f"{ROUTINE_FAILURE_PREFIX} [{routine_id}]:"


def _success_marker(routine_id: str) -> str:
    return f"{ROUTINE_SUCCESS_PREFIX} [{routine_id}]"


def _open_routine_failure(db: Session, user: dict, channel_id: str, routine_id: str) -> bool:
    messages = ordered_channel_messages(db, user, channel_id)
    last_failure = None
    last_success = None
    failure_marker = _failure_marker(routine_id)
    success_marker = _success_marker(routine_id)
    for index, message in enumerate(messages):
        if message.role != "system":
            continue
        content = str(message.content or "")
        if content.startswith(failure_marker):
            last_failure = index
        elif content.startswith(success_marker):
            last_success = index
    if last_failure is None:
        return False
    if last_success is not None and last_success > last_failure:
        return False
    return True


def _instruction_already_posted(db: Session, user: dict, channel_id: str, instruction: str) -> bool:
    messages = ordered_channel_messages(db, user, channel_id)
    return any(message.role == "user" and message.content == instruction for message in messages)


def _routine_channel_id(db: Session, user: dict, profile: AgentXProfile, routine: AgentXRoutine) -> str | None:
    if routine.channel_id:
        channel = (
            db.query(AgentXChannel)
            .filter(
                AgentXChannel.id == routine.channel_id,
                AgentXChannel.workspace_id == user["workspace_id"],
                AgentXChannel.user_id == user["id"],
            )
            .one_or_none()
        )
        if channel is not None:
            return channel.id
    main = (
        db.query(AgentXChannel)
        .filter(
            AgentXChannel.profile_id == profile.id,
            AgentXChannel.kind == "main",
            AgentXChannel.workspace_id == user["workspace_id"],
            AgentXChannel.user_id == user["id"],
        )
        .one_or_none()
    )
    return None if main is None else main.id


def _load_routines(db: Session) -> list:
    try:
        return db.query(AgentXRoutine).all()
    except Exception as exc:
        if not _missing_table(exc):
            raise
        try:
            db.rollback()
        except Exception:
            pass
        return []


def _missing_table(exc: Exception) -> bool:
    text = str(exc).lower()
    orig = getattr(exc, "orig", None)
    if orig is not None:
        text = f"{text} {orig}".lower()
    return "no such table" in text or "does not exist" in text or "undefinedtable" in text


def start_worker(app) -> None:
    global _worker_task
    if _worker_task is not None and not _worker_task.done():
        app.state.agentx_worker = _worker_task
        return

    async def _loop() -> None:
        while True:
            try:
                await asyncio.to_thread(tick)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("AgentX worker loop failed")
            await asyncio.sleep(TICK_SECONDS)

    task = asyncio.create_task(_loop())
    _worker_task = task
    app.state.agentx_worker = task
    logger.info("AgentX worker started")


async def stop_worker(app=None) -> None:
    global _worker_task
    task = _worker_task
    if app is not None:
        task = getattr(app.state, "agentx_worker", task)
    if task is None:
        return
    task.cancel()
    try:
        await task
    except (asyncio.CancelledError, Exception):
        pass
    if app is not None:
        app.state.agentx_worker = None
    _worker_task = None
    logger.info("AgentX worker stopped")


def _morning_due(profile, now: datetime, briefs) -> bool:
    local_now = _local_now(profile, now)
    brief_time = getattr(profile, "brief_time", None) or "08:00"
    if not _brief_time_reached(local_now, brief_time):
        return False
    local_date = local_now.date()
    last_failed = None
    for brief in briefs:
        if getattr(brief, "kind", None) != "morning":
            continue
        created = _as_utc(getattr(brief, "created_at", None))
        if created is None:
            continue
        if created.astimezone(_tz(profile)).date() != local_date:
            continue
        if getattr(brief, "status", "ready") == "failed":
            if last_failed is None or created > last_failed:
                last_failed = created
            continue
        return False
    if last_failed is None:
        return True
    interval = int(getattr(profile, "check_in_interval_minutes", 180) or 180)
    current = _as_utc(now) or datetime.now(timezone.utc)
    return current - last_failed >= timedelta(minutes=interval)


def _check_in_due(profile, now: datetime, briefs) -> bool:
    interval = int(getattr(profile, "check_in_interval_minutes", 180) or 180)
    current = _as_utc(now) or datetime.now(timezone.utc)
    last = None
    for brief in briefs:
        if getattr(brief, "kind", None) != "check_in":
            continue
        created = _as_utc(getattr(brief, "created_at", None))
        if created is None:
            continue
        if last is None or created > last:
            last = created
    if last is None:
        created_at = _as_utc(getattr(profile, "created_at", None))
        if created_at is None:
            return True
        last = created_at
    return current - last >= timedelta(minutes=interval)


def _briefs_for(profile, briefs) -> list:
    if not briefs:
        return []
    profile_id = getattr(profile, "id", None)
    if profile_id is None:
        return list(briefs)
    matched = []
    for brief in briefs:
        brief_profile = getattr(brief, "profile_id", None)
        if brief_profile in (None, profile_id):
            matched.append(brief)
    return matched


def _tz(profile):
    name = getattr(profile, "timezone", None)
    if name is None or str(name).strip() == "":
        name = "UTC"
    try:
        return ZoneInfo(str(name))
    except (ZoneInfoNotFoundError, Exception):
        return ZoneInfo("UTC")


def _brief_time_reached(local_now: datetime, brief_time: str) -> bool:
    try:
        hour_text, minute_text = str(brief_time).split(":")[:2]
        scheduled = (int(hour_text), int(minute_text))
    except (TypeError, ValueError):
        scheduled = (8, 0)
    return (local_now.hour, local_now.minute) >= scheduled


def _local_now(profile, now: datetime) -> datetime:
    current = _as_utc(now) or datetime.now(timezone.utc)
    return current.astimezone(_tz(profile))


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _user_for_profile(profile, system_db: Session | None = None, account_db: Session | None = None) -> dict | None:
    owned_account = False
    session = account_db
    if session is None:
        session = _account_session()
        owned_account = session is not None
    try:
        identity = _lookup_user_identity(profile, system_db=system_db, account_db=session)
        if identity is None:
            return None
        if identity.get("is_account_admin") or identity.get("workspace_role") in ELIGIBLE_ROLES:
            return identity
        return None
    finally:
        if owned_account and session is not None:
            try:
                session.close()
            except Exception:
                pass


def _lookup_user_identity(profile, system_db: Session | None, account_db: Session | None) -> dict | None:
    user_id = str(profile.user_id)
    workspace_id = str(profile.workspace_id)
    found = False
    email = None
    is_account_admin = False
    workspace_role = None
    if account_db is not None:
        tables = _table_names(account_db)
        if "um_users" in tables:
            row = _fetchone(
                account_db,
                "SELECT email FROM um_users WHERE CAST(id AS TEXT) = :user_id LIMIT 1",
                {"user_id": user_id},
            )
            if row:
                found = True
                if row[0]:
                    email = str(row[0])
        if "principals" in tables:
            row = _fetchone(
                account_db,
                "SELECT email, is_account_admin FROM principals WHERE CAST(id AS TEXT) = :user_id LIMIT 1",
                {"user_id": user_id},
            )
            if row:
                found = True
                if row[0] and not email:
                    email = str(row[0])
                is_account_admin = bool(row[1])
        if "um_account_role_assignments" in tables:
            row = _fetchone(
                account_db,
                "SELECT role_id FROM um_account_role_assignments WHERE CAST(principal_id AS TEXT) = :user_id AND role_id = 'account_admin' LIMIT 1",
                {"user_id": user_id},
            )
            if row:
                found = True
                is_account_admin = True
        if "workspace_memberships" in tables:
            row = _fetchone(
                account_db,
                "SELECT role FROM workspace_memberships WHERE CAST(workspace_id AS TEXT) = :workspace_id AND CAST(principal_id AS TEXT) = :user_id LIMIT 1",
                {"workspace_id": workspace_id, "user_id": user_id},
            )
            if row and row[0]:
                found = True
                workspace_role = str(row[0])
    if workspace_role is None and system_db is not None:
        tables = _table_names(system_db)
        if "um_workspace_role_assignments" in tables:
            row = _fetchone(
                system_db,
                "SELECT role_id FROM um_workspace_role_assignments WHERE CAST(workspace_id AS TEXT) = :workspace_id AND CAST(principal_id AS TEXT) = :user_id LIMIT 1",
                {"workspace_id": workspace_id, "user_id": user_id},
            )
            if row and row[0]:
                found = True
                workspace_role = str(row[0])
    if is_account_admin and not workspace_role:
        workspace_role = "workspace_admin"
        found = True
    if not found:
        return None
    user = {
        "id": profile.user_id,
        "workspace_id": profile.workspace_id,
        "is_account_admin": is_account_admin,
        "workspace_role": workspace_role,
    }
    if email:
        user["email"] = email
    return user


def _table_names(session: Session) -> set[str]:
    try:
        from sqlalchemy import inspect

        return set(inspect(session.get_bind()).get_table_names())
    except Exception:
        return set()


def _fetchone(session: Session, sql: str, params: dict):
    from sqlalchemy import text

    try:
        return session.execute(text(sql), params).fetchone()
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
        return None


def _account_session():
    try:
        from app.database import AccountSessionLocal
    except Exception:
        return None
    if AccountSessionLocal is None:
        return None
    try:
        return AccountSessionLocal()
    except Exception:
        return None


def _lookup_user_email(user_id: str) -> str | None:
    session = _account_session()
    if session is None:
        return None
    owned = True
    try:
        tables = _table_names(session)
        if "um_users" not in tables:
            return None
        row = _fetchone(
            session,
            "SELECT email FROM um_users WHERE CAST(id AS TEXT) = :user_id LIMIT 1",
            {"user_id": str(user_id)},
        )
        if row and row[0]:
            return str(row[0])
        return None
    except Exception:
        return None
    finally:
        if owned:
            try:
                session.close()
            except Exception:
                pass


def _load_profile(db: Session, user: dict) -> AgentXProfile:
    profile = (
        db.query(AgentXProfile)
        .filter(
            AgentXProfile.workspace_id == user["workspace_id"],
            AgentXProfile.user_id == user["id"],
        )
        .one()
    )
    return profile


def _write_brief(db: Session, user: dict, profile: AgentXProfile, kind: str, status: str, body: str) -> AgentXBrief:
    brief = AgentXBrief(
        id=new_id("axb"),
        workspace_id=user["workspace_id"],
        user_id=user["id"],
        profile_id=profile.id,
        kind=kind,
        status=status,
        body=body or "",
    )
    db.add(brief)
    db.flush()
    return brief


def _write_system_message(db: Session, user: dict, profile: AgentXProfile, body: str) -> None:
    channel = (
        db.query(AgentXChannel)
        .filter(
            AgentXChannel.profile_id == profile.id,
            AgentXChannel.kind == "main",
            AgentXChannel.workspace_id == user["workspace_id"],
            AgentXChannel.user_id == user["id"],
        )
        .one()
    )
    db.add(
        AgentXMessage(
            id=new_id("axm"),
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            channel_id=channel.id,
            role="system",
            content=body,
        )
    )


def _format_brief(kind: str, collected: dict[str, Any]) -> str:
    heading = "Morning brief" if kind == "morning" else "Check-in"
    lines = [heading]
    for key, values in (collected or {}).items():
        if not values:
            continue
        labels = [_label(value) for value in values]
        lines.append(f"{key}: {', '.join(labels)}")
    if len(lines) == 1:
        lines.append("No new workspace or personal activity.")
    return "\n".join(lines)


def _label(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return str(value.get("name") or value.get("title") or value.get("id") or value)
    return str(value)


def _open_session() -> Session | None:
    try:
        from app.database import SystemSessionLocal
    except Exception:
        return None
    if SystemSessionLocal is None:
        return None
    try:
        return SystemSessionLocal()
    except Exception:
        logger.exception("AgentX worker could not open a system DB session")
        return None
