import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.errors import missing_object, model_unavailable
from app.agentx.models import AgentXProfile
from app.agentx.profile.application.list_models import ListModels

_BRIEF_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_MIN_CHECK_IN_MINUTES = 1
_MAX_CHECK_IN_MINUTES = 10080


def _bad_request(detail: str) -> None:
    raise HTTPException(status_code=400, detail=detail)


def _validate_brief_time(value) -> str:
    if not isinstance(value, str) or not _BRIEF_TIME.fullmatch(value):
        _bad_request("brief_time must be HH:MM.")
    return value


def _validate_timezone(value) -> str | None:
    if value is None or value == "":
        return value
    if not isinstance(value, str):
        _bad_request("timezone must be a valid IANA name.")
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        _bad_request("timezone must be a valid IANA name.")
    return value


def _validate_check_in_interval(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        _bad_request("check_in_interval_minutes must be a positive integer.")
    if value < _MIN_CHECK_IN_MINUTES or value > _MAX_CHECK_IN_MINUTES:
        _bad_request("check_in_interval_minutes must be a positive integer.")
    return value


def _validate_paused(value) -> bool:
    if not isinstance(value, bool):
        _bad_request("paused must be true or false.")
    return value


class PatchProfile:
    def __init__(self, db: Session, account_db: Session | None = None):
        self.db = db
        self.account_db = account_db

    def execute(self, user: dict, **updates) -> AgentXProfile:
        require_agentx_user(user)
        profile = (
            self.db.query(AgentXProfile)
            .filter(
                AgentXProfile.workspace_id == user["workspace_id"],
                AgentXProfile.user_id == user["id"],
            )
            .one_or_none()
        )
        if profile is None:
            missing_object("profile")

        cleaned = self._clean_updates(user, updates)
        for field, value in cleaned.items():
            setattr(profile, field, value)
        self.db.commit()
        self.db.refresh(profile)
        return profile

    def _clean_updates(self, user: dict, updates: dict) -> dict:
        cleaned = {}
        if "model_endpoint_id" in updates:
            cleaned["model_endpoint_id"] = self._validate_model(user, updates["model_endpoint_id"])
        if "brief_time" in updates:
            cleaned["brief_time"] = _validate_brief_time(updates["brief_time"])
        if "timezone" in updates:
            cleaned["timezone"] = _validate_timezone(updates["timezone"])
        if "check_in_interval_minutes" in updates:
            cleaned["check_in_interval_minutes"] = _validate_check_in_interval(updates["check_in_interval_minutes"])
        if "paused" in updates:
            cleaned["paused"] = _validate_paused(updates["paused"])
        return cleaned

    def _validate_model(self, user: dict, model_endpoint_id) -> int | None:
        if model_endpoint_id is None:
            return None
        if isinstance(model_endpoint_id, bool) or not isinstance(model_endpoint_id, int):
            model_unavailable()
        if self.account_db is None:
            model_unavailable()
        allowed = {row["id"] for row in ListModels(self.account_db).execute(user)}
        if model_endpoint_id not in allowed:
            model_unavailable()
        return model_endpoint_id
