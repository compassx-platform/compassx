import pytest
from fastapi import HTTPException

from app.agentx.connectors import REGISTRY, call_connector


def test_connector_call_is_501():
    with pytest.raises(HTTPException) as exc:
        call_connector("gmail", "list_signals")
    assert exc.value.status_code == 501
    assert exc.value.detail == "Connected apps are not available in AgentX yet."


def test_connector_registry_is_empty():
    assert REGISTRY == {}


def test_connector_read_is_501():
    with pytest.raises(HTTPException) as exc:
        call_connector("calendar", "read", user={"id": "u1"}, query="today")
    assert exc.value.status_code == 501
    assert exc.value.detail == "Connected apps are not available in AgentX yet."
