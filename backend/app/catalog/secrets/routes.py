"""HTTP API for catalog secrets. Responses never include the value."""
from __future__ import annotations

import logging
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.catalog.models import UnifiedCatalogSecret
from app.catalog.secrets.errors import CatalogSecretError
from app.catalog.secrets.service import (
    create_secret,
    delete_secret,
    get_secret,
    list_secrets,
    require_manage,
    secret_securable,
    update_secret,
)
from app.database import get_account_db
from app.governance.dependencies import Guard, get_guard
from app.governance.privileges import Privilege
from app.governance.securable import Securable

logger = logging.getLogger(__name__)

router = APIRouter()


class SecretCreate(BaseModel):
    name: str
    value: str
    comment: str | None = None
    expires_at: date | None = None


class SecretUpdate(BaseModel):
    value: str | None = None
    comment: str | None = None


class SecretBindingRead(BaseModel):
    consumer_type: str
    consumer_id: str


class SecretRead(BaseModel):
    id: str
    catalog: str
    schema_name: str
    name: str
    full_name: str
    comment: str | None = None
    expires_at: date | None = None
    created_by: str
    created_at: datetime
    updated_at: datetime
    bindings: list[SecretBindingRead]


def _read(secret: UnifiedCatalogSecret) -> SecretRead:
    return SecretRead(
        id=secret.id,
        catalog=secret.catalog_name,
        schema_name=secret.schema_name,
        name=secret.name,
        full_name=secret.qualified_name,
        comment=secret.comment,
        expires_at=secret.expires_at,
        created_by=secret.created_by,
        created_at=secret.created_at,
        updated_at=secret.updated_at,
        bindings=[
            SecretBindingRead(consumer_type=row.consumer_type, consumer_id=row.consumer_id)
            for row in (secret.bindings or [])
        ],
    )


def _http(exc: CatalogSecretError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _record(guard: Guard, event_type: str, secret: UnifiedCatalogSecret, reason: str) -> None:
    from app.governance.service import _audit

    _audit(
        guard._db,
        workspace_id=guard.workspace_id,
        event_type=event_type,
        actor=guard.principal,
        securable=secret_securable(secret),
        reason=reason,
    )
    guard._db.commit()


@router.post(
    "/catalogs/{catalog_name}/schemas/{schema_name}/secrets",
    response_model=SecretRead,
    status_code=201,
)
def add_secret(
    catalog_name: str,
    schema_name: str,
    body: SecretCreate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        secret = create_secret(
            db,
            catalog_name=catalog_name,
            schema_name=schema_name,
            name=body.name,
            value=body.value,
            comment=body.comment,
            created_by=str(guard.principal.id),
            workspace_id=guard.workspace_id,
            expires_at=body.expires_at,
        )
        db.commit()
        db.refresh(secret)
        guard.claim_ownership(secret_securable(secret))
        _record(guard, "secret_create", secret, f"created {secret.qualified_name}")
        return _read(secret)
    except CatalogSecretError as exc:
        db.rollback()
        raise _http(exc) from None


@router.get("/secrets", response_model=list[SecretRead])
def read_secrets(
    catalog: str | None = Query(default=None),
    schema_name: str | None = Query(default=None),
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    rows = list_secrets(db, catalog=catalog, schema_name=schema_name)
    visible = guard.filter(
        Privilege.BROWSE,
        rows,
        lambda secret: secret_securable(secret),
    )
    return [_read(secret) for secret in visible]


@router.get("/secrets/{catalog_name}/{schema_name}/{name}", response_model=SecretRead)
def read_secret(
    catalog_name: str,
    schema_name: str,
    name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    guard.require(Privilege.BROWSE, Securable.secret(catalog_name, schema_name, name))
    try:
        secret = get_secret(db, catalog_name, schema_name, name)
    except CatalogSecretError as exc:
        raise _http(exc) from None
    return _read(secret)


@router.patch("/secrets/{catalog_name}/{schema_name}/{name}", response_model=SecretRead)
def patch_secret(
    catalog_name: str,
    schema_name: str,
    name: str,
    body: SecretUpdate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    try:
        secret = get_secret(db, catalog_name, schema_name, name)
        require_manage(guard, secret)
        fields = body.model_fields_set if hasattr(body, "model_fields_set") else body.__fields_set__
        update_secret(
            db,
            secret,
            value=body.value,
            comment=body.comment,
            comment_set="comment" in fields,
        )
        db.commit()
        db.refresh(secret)
        if body.value is not None:
            _record(guard, "secret_rotate", secret, f"rotated {secret.qualified_name}")
        return _read(secret)
    except CatalogSecretError as exc:
        db.rollback()
        raise _http(exc) from None


@router.delete("/secrets/{catalog_name}/{schema_name}/{name}", status_code=204)
def remove_secret(
    catalog_name: str,
    schema_name: str,
    name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    try:
        secret = get_secret(db, catalog_name, schema_name, name)
        require_manage(guard, secret)
        qualified = secret.qualified_name
        securable = secret_securable(secret)
        delete_secret(db, secret)
        db.commit()
        from app.governance.service import _audit

        _audit(
            guard._db,
            workspace_id=guard.workspace_id,
            event_type="secret_delete",
            actor=guard.principal,
            securable=securable,
            reason=f"deleted {qualified}",
        )
        guard._db.commit()
    except CatalogSecretError as exc:
        db.rollback()
        raise _http(exc) from None
    return None
