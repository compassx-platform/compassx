from typing import NoReturn

from fastapi import HTTPException

ACCESS_DENIED = "AgentX is available to workspace admins and developers."
MODEL_UNAVAILABLE = "The selected AgentX model is not available."
EMPTY_MESSAGE = "Message is empty."
CONNECTORS_UNAVAILABLE = "Connected apps are not available in AgentX yet."


def access_denied() -> NoReturn:
    raise HTTPException(status_code=403, detail=ACCESS_DENIED)


def missing_object(object_name: str) -> NoReturn:
    raise HTTPException(status_code=404, detail=f"{object_name} not found")


def model_unavailable() -> NoReturn:
    raise HTTPException(status_code=400, detail=MODEL_UNAVAILABLE)


def empty_message() -> NoReturn:
    raise HTTPException(status_code=400, detail=EMPTY_MESSAGE)


def connectors_unavailable() -> NoReturn:
    raise HTTPException(status_code=501, detail=CONNECTORS_UNAVAILABLE)
