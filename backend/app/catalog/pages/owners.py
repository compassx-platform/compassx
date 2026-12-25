"""Backfill catalog ownership for pages copied from ontology."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.pages.service import workspace_pages
from app.governance.models import SecurableOwner
from app.governance.securable import Securable
from app.workspace.models import Workspace

logger = logging.getLogger(__name__)


def backfill_page_owners(account_db: Session, system_db: Session) -> int:
    workspaces = list(account_db.execute(select(Workspace)).scalars())
    written = 0
    for workspace in workspaces:
        workspace_id = str(workspace.id)
        for page in workspace_pages(account_db, workspace_id):
            securable = Securable.page(page.catalog_name, page.schema_name, page.name)
            existing = system_db.execute(
                select(SecurableOwner).where(
                    SecurableOwner.workspace_id == workspace_id,
                    SecurableOwner.securable_type == securable.type.value,
                    SecurableOwner.catalog_name == securable.storage_catalog,
                    SecurableOwner.schema_name == securable.schema,
                    SecurableOwner.asset_name == securable.asset,
                )
            ).scalar_one_or_none()
            if existing is not None:
                continue
            try:
                system_db.add(
                    SecurableOwner(
                        workspace_id=workspace_id,
                        securable_type=securable.type.value,
                        catalog_name=securable.storage_catalog,
                        schema_name=securable.schema,
                        asset_name=securable.asset,
                        owner_principal_id=page.owner,
                        owner_principal_type="user",
                    )
                )
                system_db.flush()
                written += 1
            except Exception:
                system_db.rollback()
                logger.warning(
                    "Could not assign owner for page %s.%s.%s",
                    page.catalog_name,
                    page.schema_name,
                    page.name,
                )
    if written:
        system_db.commit()
    return written
