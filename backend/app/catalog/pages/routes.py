"""HTTP routes for catalog pages."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.catalog.pages.service import (
    PageError,
    add_page_asset,
    create_page,
    get_page,
    list_page_assets,
    list_pages,
    page_visible_to,
    payload,
    publish_page,
    unpublish_page,
    update_page,
)
from app.database import get_account_db
from app.dependencies import get_current_user
from app.governance.dependencies import Guard, get_guard
from app.governance.privileges import Privilege
from app.governance.securable import Securable

router = APIRouter(prefix="/api/v1/catalog", tags=["Catalog Pages"])


class PageCreate(BaseModel):
    name: str | None = None
    title: str
    description: str | None = None
    body: str | None = None
    synonyms: list[str] | None = None


class PageUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    body: str | None = None
    synonyms: list[str] | None = None


class PageAssetBody(BaseModel):
    role: str
    asset_kind: str
    asset_id: str | None = None
    external_url: str | None = None


def _owner_id(user: dict) -> str:
    return str(user.get("id") or user.get("email") or "unknown")


def _require_visible(guard: Guard, page, user: dict | None = None) -> None:
    securable = Securable.page(page.catalog_name, page.schema_name, page.name)
    user_id = ""
    if user is not None:
        user_id = _owner_id(user)
    elif getattr(guard, "principal", None) is not None:
        user_id = str(guard.principal.id)
    visible = page_visible_to(
        page,
        user_id=user_id,
        can_browse=guard.can(Privilege.BROWSE, securable),
        can_edit=guard.can(Privilege.EDIT, securable) or guard.can(Privilege.MANAGE, securable),
    )
    if not visible:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/pages")
def list_schema_pages(
    catalog_name: str,
    schema_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
    user: dict = Depends(get_current_user),
):
    rows = list_pages(db, catalog_name, schema_name)
    visible = []
    user_id = _owner_id(user)
    for row in rows:
        securable = Securable.page(catalog_name, schema_name, row.name)
        if page_visible_to(
            row,
            user_id=user_id,
            can_browse=guard.can(Privilege.BROWSE, securable),
            can_edit=guard.can(Privilege.EDIT, securable) or guard.can(Privilege.MANAGE, securable),
        ):
            item = payload(row)
            item.pop("body", None)
            visible.append(item)
    return visible


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/pages", status_code=201)
def create_schema_page(
    catalog_name: str,
    schema_name: str,
    body: PageCreate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
    user: dict = Depends(get_current_user),
):
    guard.require(Privilege.CREATE, Securable.schema_(catalog_name, schema_name))
    try:
        page = create_page(
            db,
            catalog_name=catalog_name,
            schema_name=schema_name,
            name=body.name,
            title=body.title,
            description=body.description,
            body=body.body,
            synonyms=body.synonyms,
            owner=_owner_id(user),
        )
        guard.claim_ownership(Securable.page(catalog_name, schema_name, page.name))
        db.commit()
        db.refresh(page)
        return payload(page, list_page_assets(db, page.id))
    except PageError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}")
def read_page(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
    user: dict = Depends(get_current_user),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    _require_visible(guard, page, user)
    return payload(page, list_page_assets(db, page.id))


@router.put("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}")
def save_page(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    body: PageUpdate,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    guard.require(Privilege.EDIT, Securable.page(catalog_name, schema_name, page_name))
    try:
        update_page(
            db,
            page,
            title=body.title,
            description=body.description,
            body=body.body,
            synonyms=body.synonyms,
        )
        db.commit()
        db.refresh(page)
        return payload(page, list_page_assets(db, page.id))
    except PageError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}/publish")
def publish_schema_page(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    guard.require(Privilege.MANAGE, Securable.page(catalog_name, schema_name, page_name))
    publish_page(db, page)
    db.commit()
    db.refresh(page)
    return payload(page, list_page_assets(db, page.id))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}/unpublish")
def unpublish_schema_page(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    guard.require(Privilege.MANAGE, Securable.page(catalog_name, schema_name, page_name))
    unpublish_page(db, page)
    db.commit()
    db.refresh(page)
    return payload(page, list_page_assets(db, page.id))


@router.post("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}/assets", status_code=201)
def add_schema_page_asset(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    body: PageAssetBody,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    guard.require(Privilege.EDIT, Securable.page(catalog_name, schema_name, page_name))
    try:
        row = add_page_asset(
            db,
            page,
            role=body.role,
            asset_kind=body.asset_kind,
            asset_id=body.asset_id,
            external_url=body.external_url,
        )
        db.commit()
        db.refresh(row)
        return {
            "id": row.id,
            "page_id": row.page_id,
            "role": row.role,
            "asset_kind": row.asset_kind,
            "asset_id": row.asset_id,
            "external_url": row.external_url,
        }
    except PageError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/catalogs/{catalog_name}/schemas/{schema_name}/pages/{page_name}", status_code=204)
def drop_page(
    catalog_name: str,
    schema_name: str,
    page_name: str,
    db: Session = Depends(get_account_db),
    guard: Guard = Depends(get_guard),
):
    page = get_page(db, catalog_name, schema_name, page_name)
    if page is None:
        raise HTTPException(status_code=404, detail="That page is not in this workspace.")
    guard.require(Privilege.MANAGE, Securable.page(catalog_name, schema_name, page_name))
    db.delete(page)
    db.commit()
    return None
