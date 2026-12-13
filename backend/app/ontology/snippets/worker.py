"""Background rebuild of learned ontology snippets."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from sqlalchemy.orm import Session

from app.ontology.snippets.settings import rebuild_interval_minutes
from app.ontology.snippets.store import rebuild_from_catalog

logger = logging.getLogger(__name__)


def account_settings(db: Session) -> dict:
    from app.workspace.models import Account

    account = db.query(Account).first()
    if account is None:
        return {}
    settings = getattr(account, "settings", None) or {}
    return dict(settings) if isinstance(settings, dict) else {}


def run_snippet_pass(db: Session) -> int:
    """Rebuild snippets once. Returns the minutes to sleep before the next pass."""
    minutes = rebuild_interval_minutes(account_settings(db))
    try:
        rebuild_from_catalog(db)
    except Exception:
        logger.exception("Ontology snippet rebuild failed; keeping the last snippets")
    return minutes


def _worker_loop(session_factory: Callable[[], Session]) -> None:
    logger.info("Ontology snippet worker started")
    while True:
        minutes = 60
        try:
            db = session_factory()
            try:
                minutes = run_snippet_pass(db)
            finally:
                db.close()
        except Exception:
            logger.exception("Ontology snippet worker could not read the account")
        time.sleep(minutes * 60)


def start_ontology_snippet_worker(session_factory) -> threading.Thread:
    thread = threading.Thread(
        target=_worker_loop,
        args=(session_factory,),
        name="ontology-snippet-worker",
        daemon=True,
    )
    thread.start()
    logger.info("Ontology snippet worker thread started")
    return thread
