from typing import Protocol

from fastapi import HTTPException


class AgentXConnector(Protocol):
    id: str
    label: str

    def list_signals(self, user: dict) -> list[dict]: ...

    def read(self, user: dict, query: str) -> dict: ...


REGISTRY: dict[str, AgentXConnector] = {}


def call_connector(connector_id: str, method: str, **kwargs):
    raise HTTPException(status_code=501, detail="Connected apps are not available in AgentX yet.")
