"""Read an app's git token from its catalog secret or its pasted token."""
from __future__ import annotations

import logging

from app.catalog.secrets.errors import APP_SECRET_MISSING, AppSecretUnavailable, SecretExpired, SecretUnavailable
from app.catalog.secrets.service import APP

logger = logging.getLogger(__name__)


def git_token_for_app(app) -> str | None:
    """Return the git token for this app.

    A catalog secret wins. A leftover pasted token is not used when
    git_secret_ref is set. The returned string is the token. Callers must
    not log it.
    """
    reference = getattr(app, "git_secret_ref", None)
    if reference:
        from app.database import AccountSessionLocal

        if AccountSessionLocal is None:
            logger.info("catalog secret resolve failed for app %s", getattr(app, "id", ""))
            raise AppSecretUnavailable()
        db = AccountSessionLocal()
        try:
            from app.catalog.secrets.resolve import resolve_for_consumer

            return resolve_for_consumer(db, reference, APP, str(app.id))
        except SecretExpired:
            logger.info("catalog secret expired for app %s", getattr(app, "id", ""))
            raise
        except SecretUnavailable:
            logger.info("catalog secret resolve failed for app %s", getattr(app, "id", ""))
            raise AppSecretUnavailable() from None
        except Exception:
            logger.info("catalog secret resolve failed for app %s message=%s", getattr(app, "id", ""), APP_SECRET_MISSING)
            raise AppSecretUnavailable() from None
        finally:
            db.close()

    encrypted = getattr(app, "git_pat_enc", None)
    if not encrypted:
        return None
    from app.services.encryption import decrypt_field

    return decrypt_field(encrypted) or None
