"""Attach a catalog secret to an app, provider, or MCP server."""
from __future__ import annotations

import json
import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.catalog.secrets.errors import CatalogSecretError
from app.catalog.secrets.reference import is_secret_reference, normalize_mapping
from app.catalog.secrets.service import (
    AI_PROVIDER,
    APP,
    MCP_SERVER,
    attach_reference,
    clear_consumer_bindings,
    names_for_consumer,
    replace_consumer_bindings,
)
from app.services.encryption import decrypt_field, encrypt_field

logger = logging.getLogger(__name__)


def _http(exc: CatalogSecretError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def reject_plaintext_reference(value: str | None) -> None:
    if value and is_secret_reference(value):
        raise HTTPException(status_code=400, detail="Expected catalog.schema.secret")


def apply_app_secret(guard, app, *, reference: str | None, pasted_token: str | None, credential_type: str | None) -> None:
    """Update the app's git credential. The caller commits the app row."""
    from app.database import AccountSessionLocal

    reject_plaintext_reference(pasted_token)
    if reference and pasted_token:
        raise HTTPException(status_code=400, detail="Send either a pasted token or a catalog secret.")
    if reference:
        if AccountSessionLocal is None:
            raise HTTPException(status_code=400, detail="Expected catalog.schema.secret")
        account = AccountSessionLocal()
        try:
            stored = attach_reference(
                account,
                guard,
                reference=reference,
                consumer_type=APP,
                consumer_id=app.id,
                workspace_id=app.workspace_id,
            )
            account.commit()
        except CatalogSecretError as exc:
            account.rollback()
            raise _http(exc) from None
        except HTTPException:
            account.rollback()
            raise
        finally:
            account.close()
        app.git_secret_ref = stored
        app.git_credential_type = "catalog_secret"
        app.git_pat_enc = None
        return
    if pasted_token:
        _clear_app_binding(app)
        app.git_pat_enc = encrypt_field(pasted_token)
        app.git_secret_ref = None
        if credential_type:
            app.git_credential_type = credential_type
        else:
            app.git_credential_type = "pat"
        return
    if credential_type == "none":
        _clear_app_binding(app)
        app.git_pat_enc = None
        app.git_secret_ref = None
        app.git_credential_type = "none"
        return
    if credential_type and credential_type != "catalog_secret":
        if getattr(app, "git_secret_ref", None):
            _clear_app_binding(app)
            app.git_secret_ref = None
        app.git_credential_type = credential_type


def _clear_app_binding(app) -> None:
    from app.database import AccountSessionLocal

    if AccountSessionLocal is None:
        return
    account = AccountSessionLocal()
    try:
        clear_consumer_bindings(account, consumer_type=APP, consumer_id=app.id)
        account.commit()
    except Exception:
        account.rollback()
        logger.info("catalog secret unbind failed for app %s", app.id)
    finally:
        account.close()


def apply_provider_secret(db: Session, guard, provider, *, api_key: str | None, secret_ref: str | None, secret_ref_set: bool) -> None:
    reject_plaintext_reference(api_key)
    if secret_ref_set and secret_ref and api_key:
        raise HTTPException(status_code=400, detail="Send either an API key or a catalog secret.")
    if secret_ref_set and secret_ref:
        stored = attach_reference(
            db,
            guard,
            reference=secret_ref,
            consumer_type=AI_PROVIDER,
            consumer_id=str(provider.id),
            workspace_id=str(provider.workspace_id or ""),
        )
        provider.secret_ref = stored
        provider.api_key_enc = None
        return
    if secret_ref_set and not secret_ref:
        clear_consumer_bindings(db, consumer_type=AI_PROVIDER, consumer_id=str(provider.id))
        provider.secret_ref = None
    if api_key:
        clear_consumer_bindings(db, consumer_type=AI_PROVIDER, consumer_id=str(provider.id))
        provider.api_key_enc = encrypt_field(api_key)
        provider.secret_ref = None
    elif api_key == "":
        provider.api_key_enc = None


def apply_mcp_material(db: Session, guard, server, *, auth_headers, env_vars, auth_set: bool, env_set: bool) -> None:
    """Store header and env maps, rewriting secret references and refreshing bindings."""
    if auth_set:
        rewritten, _names = normalize_mapping(auth_headers)
        server.auth_config_enc = encrypt_field(json.dumps(rewritten)) if rewritten else None
    if env_set:
        rewritten, _names = normalize_mapping(env_vars)
        server.env_vars_enc = encrypt_field(json.dumps(rewritten)) if rewritten else None
    if not auth_set and not env_set:
        return
    headers = _decrypt_map(server.auth_config_enc)
    env = _decrypt_map(server.env_vars_enc)
    _headers, header_names = normalize_mapping(headers)
    _env, env_names = normalize_mapping(env)
    secrets = []
    seen = set()
    for name in header_names + env_names:
        if name in seen:
            continue
        seen.add(name)
        from app.catalog.secrets.service import get_secret_by_reference, require_catalog_visible, require_manage

        secret = get_secret_by_reference(db, name)
        require_catalog_visible(db, secret.catalog_name, str(server.workspace_id or ""))
        require_manage(guard, secret)
        secrets.append(secret)
    replace_consumer_bindings(
        db,
        consumer_type=MCP_SERVER,
        consumer_id=str(server.id),
        workspace_id=str(server.workspace_id or ""),
        secrets=secrets,
        created_by=str(guard.principal.id) if guard is not None else "system",
    )


def _decrypt_map(encrypted: str | None) -> dict:
    if not encrypted:
        return {}
    try:
        decoded = decrypt_field(encrypted)
        loaded = json.loads(decoded) if decoded else {}
    except Exception:
        return {}
    return loaded if isinstance(loaded, dict) else {}


def load_mcp_runtime_maps(db: Session, server) -> tuple[dict, dict]:
    """Decrypt stored maps and replace secret references for this server."""
    from app.catalog.secrets.resolve import resolve_mapping

    headers = resolve_mapping(db, _decrypt_map(server.auth_config_enc), MCP_SERVER, str(server.id))
    env = resolve_mapping(db, _decrypt_map(server.env_vars_enc), MCP_SERVER, str(server.id))
    return headers, env
    return names_for_consumer(db, MCP_SERVER, str(server_id))


def release_consumer(db: Session, consumer_type: str, consumer_id: str) -> None:
    clear_consumer_bindings(db, consumer_type=consumer_type, consumer_id=consumer_id)
