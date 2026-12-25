"""Workspace startup: run Alembic migrations then first-boot initialiser.

Called once from app lifespan. Idempotent.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def _run_alembic(config_file: str, db_url: str) -> None:
    """Run `alembic upgrade head` for a given config file and DB URL."""
    from alembic.config import Config
    from alembic import command

    # Config file path is relative to the backend/ directory
    backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg_path = os.path.join(backend_dir, config_file)

    cfg = Config(cfg_path)
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")
    logger.info("Alembic upgrade head complete: %s", config_file)


def run_workspace_startup() -> None:
    """Run system DB migrations, data DB migrations, then first boot."""
    from app.config import settings
    from app.database import AccountSessionLocal

    # Automatic Alembic migrations on startup are disabled to prevent server boot hanging.
    # Run alembic migrations manually via CLI when necessary.
    # Rewrite stored MinIO/SeaweedFS provider names, then ensure the bucket exists.
    if AccountSessionLocal is not None:
        db = AccountSessionLocal()
        try:
            from app.workspace.storage_resolver import rewrite_legacy_bundled_storage_names
            rewrite_legacy_bundled_storage_names(db)
        except Exception as rewrite_err:
            db.rollback()
            logger.warning("Could not rewrite legacy object-store backend names: %s", rewrite_err)
        finally:
            db.close()

    # Auto-ensure default storage bucket exists (RustFS / S3)
    try:
        from app.workspace.storage_resolver import ensure_default_storage_bucket
        ensure_default_storage_bucket()
    except Exception as bucket_err:
        logger.warning("Could not auto-ensure default storage bucket: %s", bucket_err)

    try:
        from app.database import AccountSessionLocal, SystemSessionLocal
        from app.catalog.pages.owners import backfill_page_owners

        if AccountSessionLocal is not None and SystemSessionLocal is not None:
            account_db = AccountSessionLocal()
            system_db = SystemSessionLocal()
            try:
                backfill_page_owners(account_db, system_db)
            finally:
                account_db.close()
                system_db.close()
    except Exception as owner_err:
        logger.warning("Could not backfill catalog page owners: %s", owner_err)

    # 3. First boot (create account + admin + system catalog if empty)
    if AccountSessionLocal is None:
        logger.error("AccountSessionLocal not initialised — skipping first boot")
        return

    try:
        from app.workspace.first_boot import FirstBootRunner
        runner = FirstBootRunner(settings.resolved_system_db_url)
        db = AccountSessionLocal()
        try:
            runner.run(db)
        finally:
            db.close()
    except Exception:
        logger.exception("FirstBootRunner failed")
        raise
