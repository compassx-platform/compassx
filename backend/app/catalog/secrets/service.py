"""Load and change catalog secrets. Decrypt is not this module's job."""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session, joinedload

from app.catalog.models import (
    CatalogSecretBinding,
    CatalogWorkspaceBinding,
    UnifiedCatalog,
    UnifiedCatalogSchema,
    UnifiedCatalogSecret,
)
from app.catalog.secrets.errors import CatalogSecretError, SecretExpired, SecretUnavailable
from app.catalog.secrets.reference import (
    full_name,
    parse_secret_reference,
    validate_secret_name,
    validate_secret_value,
)
from app.governance.privileges import Privilege
from app.governance.securable import Securable
from app.services.encryption import encrypt_field

logger = logging.getLogger(__name__)

APP = "app"
AI_PROVIDER = "ai_provider"
MCP_SERVER = "mcp_server"
SINGLE_CONSUMERS = frozenset({APP, AI_PROVIDER})


def catalog_visible_to_workspace(db: Session, catalog_name: str, workspace_id: str | None) -> bool:
    catalog = db.query(UnifiedCatalog).filter(UnifiedCatalog.name == catalog_name).one_or_none()
    if catalog is None:
        return False
    if catalog.all_workspaces:
        return True
    if not workspace_id:
        return False
    binding = (
        db.query(CatalogWorkspaceBinding)
        .filter(
            CatalogWorkspaceBinding.catalog_id == catalog.id,
            CatalogWorkspaceBinding.workspace_id == str(workspace_id),
        )
        .first()
    )
    return binding is not None


def require_catalog_visible(db: Session, catalog_name: str, workspace_id: str | None) -> None:
    if not catalog_visible_to_workspace(db, catalog_name, workspace_id):
        raise CatalogSecretError(
            f"Catalog {catalog_name} is not available to this workspace.",
            status_code=400,
        )


def get_schema(db: Session, catalog_name: str, schema_name: str) -> UnifiedCatalogSchema:
    schema = (
        db.query(UnifiedCatalogSchema)
        .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
        .filter(UnifiedCatalog.name == catalog_name, UnifiedCatalogSchema.name == schema_name)
        .one_or_none()
    )
    if schema is None:
        raise CatalogSecretError(
            f"Schema {catalog_name}.{schema_name} was not found.",
            status_code=404,
        )
    return schema


def get_secret(db: Session, catalog_name: str, schema_name: str, name: str) -> UnifiedCatalogSecret:
    schema = get_schema(db, catalog_name, schema_name)
    secret = (
        db.query(UnifiedCatalogSecret)
        .options(joinedload(UnifiedCatalogSecret.bindings))
        .filter(
            UnifiedCatalogSecret.schema_id == schema.id,
            UnifiedCatalogSecret.name == name,
        )
        .one_or_none()
    )
    if secret is None:
        raise CatalogSecretError(
            f"Secret {full_name(catalog_name, schema_name, name)} was not found.",
            status_code=404,
        )
    return secret


def get_secret_by_reference(db: Session, reference: str) -> UnifiedCatalogSecret:
    catalog_name, schema_name, name = parse_secret_reference(reference)
    return get_secret(db, catalog_name, schema_name, name)


def list_secrets(
    db: Session,
    *,
    catalog: str | None = None,
    schema_name: str | None = None,
) -> list[UnifiedCatalogSecret]:
    query = (
        db.query(UnifiedCatalogSecret)
        .join(UnifiedCatalogSchema, UnifiedCatalogSecret.schema_id == UnifiedCatalogSchema.id)
        .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
        .options(joinedload(UnifiedCatalogSecret.bindings), joinedload(UnifiedCatalogSecret.schema).joinedload(UnifiedCatalogSchema.catalog))
    )
    if catalog:
        query = query.filter(UnifiedCatalog.name == catalog)
    if schema_name:
        query = query.filter(UnifiedCatalogSchema.name == schema_name)
    rows = query.order_by(UnifiedCatalog.name, UnifiedCatalogSchema.name, UnifiedCatalogSecret.name).all()
    seen: set[str] = set()
    unique: list[UnifiedCatalogSecret] = []
    for secret in rows:
        if secret.id in seen:
            continue
        seen.add(secret.id)
        unique.append(secret)
    return unique


def create_secret(
    db: Session,
    *,
    catalog_name: str,
    schema_name: str,
    name: str,
    value: str,
    comment: str | None,
    created_by: str,
    workspace_id: str | None,
    expires_at: date | None = None,
) -> UnifiedCatalogSecret:
    require_catalog_visible(db, catalog_name, workspace_id)
    schema = get_schema(db, catalog_name, schema_name)
    clean_name = validate_secret_name(name)
    clean_value = validate_secret_value(value)
    existing = (
        db.query(UnifiedCatalogSecret)
        .filter(UnifiedCatalogSecret.schema_id == schema.id, UnifiedCatalogSecret.name == clean_name)
        .first()
    )
    if existing is not None:
        raise CatalogSecretError(
            f"Secret {full_name(catalog_name, schema_name, clean_name)} already exists.",
            status_code=400,
        )
    secret = UnifiedCatalogSecret(
        schema_id=schema.id,
        name=clean_name,
        value_enc=encrypt_field(clean_value),
        comment=(comment or "").strip() or None,
        created_by=created_by,
        expires_at=_expiry_date(expires_at),
    )
    db.add(secret)
    db.flush()
    return secret


def update_secret(
    db: Session,
    secret: UnifiedCatalogSecret,
    *,
    value: str | None = None,
    comment: str | None = None,
    comment_set: bool = False,
) -> UnifiedCatalogSecret:
    if value is not None:
        secret.value_enc = encrypt_field(validate_secret_value(value))
    if comment_set:
        secret.comment = (comment or "").strip() or None
    db.flush()
    return secret


def delete_secret(db: Session, secret: UnifiedCatalogSecret) -> None:
    db.delete(secret)
    db.flush()


def secret_securable(secret: UnifiedCatalogSecret) -> Securable:
    return Securable.secret(secret.catalog_name, secret.schema_name, secret.name)


def require_manage(guard, secret: UnifiedCatalogSecret) -> None:
    guard.require(Privilege.MANAGE, secret_securable(secret))


def replace_consumer_bindings(
    db: Session,
    *,
    consumer_type: str,
    consumer_id: str,
    workspace_id: str | None,
    secrets: list[UnifiedCatalogSecret],
    created_by: str,
) -> None:
    """Point this consumer at exactly these secrets."""
    wanted = {secret.id for secret in secrets}
    current = (
        db.query(CatalogSecretBinding)
        .filter(
            CatalogSecretBinding.consumer_type == consumer_type,
            CatalogSecretBinding.consumer_id == str(consumer_id),
        )
        .all()
    )
    for row in current:
        if row.secret_id not in wanted:
            db.delete(row)
    have = {row.secret_id for row in current}
    for secret in secrets:
        if secret.id in have:
            continue
        db.add(
            CatalogSecretBinding(
                secret_id=secret.id,
                consumer_type=consumer_type,
                consumer_id=str(consumer_id),
                workspace_id=str(workspace_id or ""),
                created_by=created_by,
            )
        )
    if consumer_type in SINGLE_CONSUMERS and len(secrets) > 1:
        raise CatalogSecretError("This consumer can use one catalog secret.", status_code=400)
    db.flush()


def clear_consumer_bindings(db: Session, *, consumer_type: str, consumer_id: str) -> None:
    (
        db.query(CatalogSecretBinding)
        .filter(
            CatalogSecretBinding.consumer_type == consumer_type,
            CatalogSecretBinding.consumer_id == str(consumer_id),
        )
        .delete(synchronize_session=False)
    )
    db.flush()


def names_for_consumer(db: Session, consumer_type: str, consumer_id: str) -> list[str]:
    rows = (
        db.query(UnifiedCatalogSecret)
        .join(CatalogSecretBinding, CatalogSecretBinding.secret_id == UnifiedCatalogSecret.id)
        .options(joinedload(UnifiedCatalogSecret.schema).joinedload(UnifiedCatalogSchema.catalog))
        .filter(
            CatalogSecretBinding.consumer_type == consumer_type,
            CatalogSecretBinding.consumer_id == str(consumer_id),
        )
        .all()
    )
    return sorted(row.qualified_name for row in rows)


def attach_reference(
    db: Session,
    guard,
    *,
    reference: str,
    consumer_type: str,
    consumer_id: str,
    workspace_id: str | None,
) -> str:
    """Bind one secret to a consumer. Returns the stored three-part name."""
    secret = get_secret_by_reference(db, reference)
    require_catalog_visible(db, secret.catalog_name, workspace_id)
    require_manage(guard, secret)
    replace_consumer_bindings(
        db,
        consumer_type=consumer_type,
        consumer_id=consumer_id,
        workspace_id=workspace_id,
        secrets=[secret],
        created_by=str(guard.principal.id),
    )
    logger.info(
        "catalog secret bound secret=%s consumer=%s:%s",
        secret.qualified_name,
        consumer_type,
        consumer_id,
    )
    return secret.qualified_name


def resolve_bound_value(db: Session, reference: str, consumer_type: str, consumer_id: str) -> str:
    """Return the plaintext when this consumer is bound to this secret.

    A catalog SELECT grant cannot reach the value through here.
    """
    from app.services.encryption import decrypt_field

    try:
        secret = get_secret_by_reference(db, reference)
    except CatalogSecretError:
        catalog_name, schema_name, name = parse_secret_reference(reference)
        missing = full_name(catalog_name, schema_name, name)
        logger.info(
            "catalog secret resolve failed secret=%s consumer=%s:%s",
            missing,
            consumer_type,
            consumer_id,
        )
        raise SecretUnavailable(missing) from None
    bound = (
        db.query(CatalogSecretBinding)
        .filter(
            CatalogSecretBinding.secret_id == secret.id,
            CatalogSecretBinding.consumer_type == consumer_type,
            CatalogSecretBinding.consumer_id == str(consumer_id),
        )
        .first()
    )
    if bound is None:
        logger.info(
            "catalog secret resolve failed secret=%s consumer=%s:%s",
            secret.qualified_name,
            consumer_type,
            consumer_id,
        )
        raise SecretUnavailable(secret.qualified_name)
    if _is_expired(secret.expires_at):
        logger.info(
            "catalog secret expired secret=%s consumer=%s:%s",
            secret.qualified_name,
            consumer_type,
            consumer_id,
        )
        raise SecretExpired(secret.qualified_name)
    return decrypt_field(secret.value_enc)


def _expiry_date(value: date | datetime | None) -> date | None:
    if value is None:
        return None
    day = value.date() if isinstance(value, datetime) else value
    if day < datetime.now(timezone.utc).date():
        raise CatalogSecretError("Expiry date must be today or later.")
    return day


def _is_expired(value: date | datetime | None) -> bool:
    if value is None:
        return False
    day = value.date() if isinstance(value, datetime) else value
    return day < datetime.now(timezone.utc).date()
