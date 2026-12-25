"""Persist catalog pages and keep their current draft/publish purpose."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.metric_views.service import visible_catalog_names
from app.catalog.models import (
    CatalogWorkspaceBinding,
    UnifiedCatalog,
    UnifiedCatalogMetricView,
    UnifiedCatalogPage,
    UnifiedCatalogPageAsset,
    UnifiedCatalogSchema,
    UnifiedCatalogTable,
)

_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,62}\Z")
MAX_BODY_LEN = 100_000
MAX_SYNONYMS = 20
MAX_SYNONYM_LEN = 80

NAME_MESSAGE = "Use a page name that starts with a letter and contains only letters, numbers, and underscores."
EXISTS_MESSAGE = "That name is already used in this schema."
SCHEMA_MESSAGE = "That schema is not available."
BODY_MESSAGE = "A page body is at most 100000 characters."
SYNONYM_MESSAGE = "A page can have 20 synonyms of 80 characters."
TITLE_MESSAGE = "A page title is required."
ROLE_MESSAGE = "Choose related or source."
STATUS_MESSAGE = "Choose draft or published."


class PageError(Exception):
    """Raised when a catalog page operation is invalid."""


def validate_name(name: str) -> str:
    stripped = (name or "").strip()
    if not _IDENT.match(stripped):
        raise PageError(NAME_MESSAGE)
    return stripped


def slug_from_title(title: str) -> str:
    raw = re.sub(r"[^A-Za-z0-9_]+", "_", (title or "").strip())
    raw = raw.strip("_")
    if not raw or not raw[0].isalpha():
        raw = f"page_{raw}" if raw else "page"
    return raw[:63]


def _validate_title(title: str) -> str:
    stripped = (title or "").strip()
    if not stripped:
        raise PageError(TITLE_MESSAGE)
    if len(stripped) > 200:
        raise PageError("A page title is at most 200 characters.")
    return stripped


def _validate_body(body: str | None) -> None:
    if body is not None and len(body) > MAX_BODY_LEN:
        raise PageError(BODY_MESSAGE)


def _validate_synonyms(synonyms: list | None) -> list[str]:
    if synonyms is None:
        return []
    if len(synonyms) > MAX_SYNONYMS:
        raise PageError(SYNONYM_MESSAGE)
    cleaned: list[str] = []
    for synonym in synonyms:
        text = str(synonym)
        if len(text) > MAX_SYNONYM_LEN:
            raise PageError(SYNONYM_MESSAGE)
        cleaned.append(text)
    return cleaned


def _schema_row(db: Session, catalog_name: str, schema_name: str) -> UnifiedCatalogSchema:
    catalog = db.execute(
        select(UnifiedCatalog).where(UnifiedCatalog.name == catalog_name)
    ).scalar_one_or_none()
    if catalog is None:
        raise PageError(SCHEMA_MESSAGE)
    schema = db.execute(
        select(UnifiedCatalogSchema).where(
            UnifiedCatalogSchema.catalog_id == catalog.id,
            UnifiedCatalogSchema.name == schema_name,
        )
    ).scalar_one_or_none()
    if schema is None:
        raise PageError(SCHEMA_MESSAGE)
    return schema


def _name_taken(db: Session, catalog_name: str, schema_name: str, name: str) -> bool:
    existing_page = db.execute(
        select(UnifiedCatalogPage.id).where(
            UnifiedCatalogPage.catalog_name == catalog_name,
            UnifiedCatalogPage.schema_name == schema_name,
            UnifiedCatalogPage.name == name,
        )
    ).scalar_one_or_none()
    if existing_page:
        return True
    try:
        with db.begin_nested():
            existing_view = db.execute(
                select(UnifiedCatalogMetricView.id).where(
                    UnifiedCatalogMetricView.catalog_name == catalog_name,
                    UnifiedCatalogMetricView.schema_name == schema_name,
                    UnifiedCatalogMetricView.name == name,
                )
            ).scalar_one_or_none()
            if existing_view:
                return True
    except Exception:
        pass
    try:
        schema = _schema_row(db, catalog_name, schema_name)
        with db.begin_nested():
            existing_table = db.execute(
                select(UnifiedCatalogTable.id).where(
                    UnifiedCatalogTable.schema_id == schema.id,
                    UnifiedCatalogTable.name == name,
                )
            ).scalar_one_or_none()
            return existing_table is not None
    except Exception:
        return False


def unique_name(db: Session, catalog_name: str, schema_name: str, base: str) -> str:
    candidate = validate_name(base) if _IDENT.match(base or "") else slug_from_title(base)
    if not _name_taken(db, catalog_name, schema_name, candidate):
        return candidate
    for index in range(2, 1000):
        suffix = f"_{index}"
        trimmed = candidate[: 63 - len(suffix)]
        next_name = f"{trimmed}{suffix}"
        if not _name_taken(db, catalog_name, schema_name, next_name):
            return next_name
    raise PageError(EXISTS_MESSAGE)


def payload(page: UnifiedCatalogPage, assets: list[UnifiedCatalogPageAsset] | None = None) -> dict[str, Any]:
    data = {
        "id": page.id,
        "catalog_name": page.catalog_name,
        "schema_name": page.schema_name,
        "name": page.name,
        "title": page.title,
        "description": page.description,
        "body": page.body,
        "synonyms": page.synonyms or [],
        "status": page.status,
        "owner": page.owner,
        "created_by": page.created_by,
        "published_at": page.published_at.isoformat() if page.published_at else None,
        "created_at": page.created_at.isoformat() if page.created_at else None,
        "updated_at": page.updated_at.isoformat() if page.updated_at else None,
    }
    if assets is not None:
        data["assets"] = [
            {
                "id": row.id,
                "page_id": row.page_id,
                "role": row.role,
                "asset_kind": row.asset_kind,
                "asset_id": row.asset_id,
                "external_url": row.external_url,
            }
            for row in assets
        ]
    return data


def list_pages(db: Session, catalog_name: str, schema_name: str) -> list[UnifiedCatalogPage]:
    return list(
        db.execute(
            select(UnifiedCatalogPage).where(
                UnifiedCatalogPage.catalog_name == catalog_name,
                UnifiedCatalogPage.schema_name == schema_name,
            )
        ).scalars()
    )


def get_page(
    db: Session, catalog_name: str, schema_name: str, name: str
) -> UnifiedCatalogPage | None:
    return db.execute(
        select(UnifiedCatalogPage).where(
            UnifiedCatalogPage.catalog_name == catalog_name,
            UnifiedCatalogPage.schema_name == schema_name,
            UnifiedCatalogPage.name == name,
        )
    ).scalar_one_or_none()


def get_page_by_id(db: Session, page_id: str) -> UnifiedCatalogPage | None:
    return db.get(UnifiedCatalogPage, page_id)


def list_page_assets(db: Session, page_id: str) -> list[UnifiedCatalogPageAsset]:
    return list(
        db.execute(
            select(UnifiedCatalogPageAsset).where(UnifiedCatalogPageAsset.page_id == page_id)
        ).scalars()
    )


def workspace_pages(db: Session, workspace_id: str | None) -> list[UnifiedCatalogPage]:
    try:
        with db.begin_nested():
            names = visible_catalog_names(db, workspace_id)
    except Exception:
        return []
    if not names:
        return []
    return list(
        db.execute(
            select(UnifiedCatalogPage).where(UnifiedCatalogPage.catalog_name.in_(names))
        ).scalars()
    )


def default_placement(db: Session, workspace_id: str | None) -> tuple[str, str]:
    catalogs = list(db.execute(select(UnifiedCatalog)).scalars())
    chosen: UnifiedCatalog | None = None
    if workspace_id:
        try:
            with db.begin_nested():
                bindings = list(
                    db.execute(
                        select(CatalogWorkspaceBinding).where(
                            CatalogWorkspaceBinding.workspace_id == workspace_id
                        )
                    ).scalars()
                )
        except Exception:
            bindings = []
        default_ids = {row.catalog_id for row in bindings if row.is_default}
        bound_ids = {row.catalog_id for row in bindings}
        for catalog in catalogs:
            if catalog.id in default_ids:
                chosen = catalog
                break
        if chosen is None:
            for catalog in catalogs:
                if catalog.all_workspaces or catalog.id in bound_ids:
                    chosen = catalog
                    break
    if chosen is None and catalogs:
        chosen = catalogs[0]
    if chosen is None:
        raise PageError(SCHEMA_MESSAGE)
    schema = db.execute(
        select(UnifiedCatalogSchema).where(
            UnifiedCatalogSchema.catalog_id == chosen.id,
            UnifiedCatalogSchema.name == "default",
        )
    ).scalar_one_or_none()
    if schema is None:
        schema = db.execute(
            select(UnifiedCatalogSchema).where(UnifiedCatalogSchema.catalog_id == chosen.id)
        ).scalars().first()
    if schema is None:
        raise PageError(SCHEMA_MESSAGE)
    return chosen.name, schema.name


def create_page(
    db: Session,
    *,
    catalog_name: str,
    schema_name: str,
    name: str | None,
    title: str,
    description: str | None,
    body: str | None,
    synonyms: list | None,
    owner: str,
) -> UnifiedCatalogPage:
    title = _validate_title(title)
    _validate_body(body)
    synonyms = _validate_synonyms(synonyms)
    _schema_row(db, catalog_name, schema_name)
    page_name = validate_name(name) if name else unique_name(db, catalog_name, schema_name, slug_from_title(title))
    if name and _name_taken(db, catalog_name, schema_name, page_name):
        raise PageError(EXISTS_MESSAGE)
    page = UnifiedCatalogPage(
        catalog_name=catalog_name,
        schema_name=schema_name,
        name=page_name,
        title=title,
        description=description,
        body=body,
        synonyms=synonyms,
        status="draft",
        owner=owner,
        created_by=owner,
    )
    db.add(page)
    db.flush()
    return page


def update_page(
    db: Session,
    page: UnifiedCatalogPage,
    *,
    title: str | None = None,
    description: str | None = None,
    body: str | None = None,
    synonyms: list | None = None,
) -> UnifiedCatalogPage:
    if title is not None:
        page.title = _validate_title(title)
    if description is not None:
        page.description = description or None
    if body is not None:
        _validate_body(body)
        page.body = body
    if synonyms is not None:
        page.synonyms = _validate_synonyms(synonyms)
    page.updated_at = datetime.now(timezone.utc)
    db.flush()
    return page


def publish_page(db: Session, page: UnifiedCatalogPage) -> UnifiedCatalogPage:
    page.status = "published"
    page.published_at = datetime.now(timezone.utc)
    page.updated_at = datetime.now(timezone.utc)
    db.flush()
    return page


def unpublish_page(db: Session, page: UnifiedCatalogPage) -> UnifiedCatalogPage:
    page.status = "draft"
    page.published_at = None
    page.updated_at = datetime.now(timezone.utc)
    db.flush()
    return page


def add_page_asset(
    db: Session,
    page: UnifiedCatalogPage,
    *,
    role: str,
    asset_kind: str,
    asset_id: str | None,
    external_url: str | None,
) -> UnifiedCatalogPageAsset:
    if role not in ("related", "source"):
        raise PageError(ROLE_MESSAGE)
    if not asset_kind:
        raise PageError("Choose an asset kind.")
    if asset_id:
        existing = db.execute(
            select(UnifiedCatalogPageAsset).where(
                UnifiedCatalogPageAsset.page_id == page.id,
                UnifiedCatalogPageAsset.role == role,
                UnifiedCatalogPageAsset.asset_kind == asset_kind,
                UnifiedCatalogPageAsset.asset_id == asset_id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    row = UnifiedCatalogPageAsset(
        page_id=page.id,
        role=role,
        asset_kind=asset_kind,
        asset_id=asset_id,
        external_url=external_url,
    )
    db.add(row)
    db.flush()
    return row


def page_visible_to(
    page: UnifiedCatalogPage,
    *,
    user_id: str,
    can_browse: bool,
    can_edit: bool,
) -> bool:
    if page.status == "published":
        return can_browse
    if page.owner == user_id:
        return True
    return can_edit
