from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.agentx.access import require_agentx_user
from app.agentx.models import AgentXChannel, AgentXProfile


class GetProfile:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, default_model_endpoint_id: int | None = None) -> AgentXProfile:
        require_agentx_user(user)
        profile = self._load_profile(user)
        if profile is not None:
            self._ensure_main_channel(user, profile)
            return profile

        try:
            profile = AgentXProfile(
                workspace_id=user["workspace_id"],
                user_id=user["id"],
                model_endpoint_id=default_model_endpoint_id,
            )
            self.db.add(profile)
            self.db.flush()
            self.db.add(self._new_main_channel(user, profile))
            self.db.commit()
            self.db.refresh(profile)
            return profile
        except IntegrityError:
            self.db.rollback()
            profile = self._load_profile(user)
            if profile is None:
                raise
            self._ensure_main_channel(user, profile)
            return profile

    def _load_profile(self, user: dict) -> AgentXProfile | None:
        return (
            self.db.query(AgentXProfile)
            .filter(
                AgentXProfile.workspace_id == user["workspace_id"],
                AgentXProfile.user_id == user["id"],
            )
            .one_or_none()
        )

    def _load_main_channel(self, user: dict, profile: AgentXProfile) -> AgentXChannel | None:
        return (
            self.db.query(AgentXChannel)
            .filter(
                AgentXChannel.profile_id == profile.id,
                AgentXChannel.kind == "main",
                AgentXChannel.workspace_id == user["workspace_id"],
                AgentXChannel.user_id == user["id"],
            )
            .one_or_none()
        )

    def _new_main_channel(self, user: dict, profile: AgentXProfile) -> AgentXChannel:
        return AgentXChannel(
            workspace_id=user["workspace_id"],
            user_id=user["id"],
            profile_id=profile.id,
            kind="main",
            name="Thread",
        )

    def _ensure_main_channel(self, user: dict, profile: AgentXProfile) -> AgentXChannel:
        channel = self._load_main_channel(user, profile)
        if channel is not None:
            return channel
        try:
            channel = self._new_main_channel(user, profile)
            self.db.add(channel)
            self.db.commit()
            self.db.refresh(channel)
            return channel
        except IntegrityError:
            self.db.rollback()
            channel = self._load_main_channel(user, profile)
            if channel is None:
                raise
            return channel
