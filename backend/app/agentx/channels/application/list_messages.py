from sqlalchemy.orm import Session

from app.agentx.access import load_owned, require_agentx_user
from app.agentx.models import AgentXChannel, AgentXMessage
from app.agentx.runtime.turn import ordered_channel_messages


class ListMessages:
    def __init__(self, db: Session):
        self.db = db

    def execute(self, user: dict, channel_id: str) -> list[AgentXMessage]:
        require_agentx_user(user)
        channel = load_owned(self.db, AgentXChannel, channel_id, user)
        return ordered_channel_messages(self.db, user, channel.id)
