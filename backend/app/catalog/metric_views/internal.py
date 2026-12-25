"""Internal Cube model endpoints."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy.orm import Session

from app.catalog.metric_views.service import workspace_model_files, workspace_schema_version
from app.database import get_account_db

router = APIRouter(tags=["internal-cube"])


def _token() -> str:
    return (os.environ.get("CUBE_SERVICE_TOKEN") or os.environ.get("COMPASSX_CUBE_TOKEN") or "").strip()


def _require_bearer(authorization: str | None) -> None:
    token = _token()
    if not token or not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Unauthorized")
    if authorization[len("Bearer ") :] != token:
        raise HTTPException(status_code=401, detail="Unauthorized")


@router.get("/internal/cube/models")
def cube_models(
    workspace_id: str = Query(...),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_account_db),
):
    _require_bearer(authorization)
    return {"files": workspace_model_files(db, workspace_id)}


@router.get("/internal/cube/schema-version")
def cube_schema_version(
    workspace_id: str = Query(...),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_account_db),
):
    _require_bearer(authorization)
    return {"version": workspace_schema_version(db, workspace_id)}
