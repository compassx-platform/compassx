"""Turn stored secret references into values for one bound consumer."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.catalog.secrets.reference import embedded_secret_names
from app.catalog.secrets.service import AI_PROVIDER, resolve_bound_value


def resolve_for_consumer(db: Session, reference: str, consumer_type: str, consumer_id: str) -> str:
    return resolve_bound_value(db, reference, consumer_type, consumer_id)


def resolve_text(db: Session, text: str, consumer_type: str, consumer_id: str) -> str:
    """Replace every {{secrets/catalog.schema.name}} marker in text."""
    names = embedded_secret_names(text)
    if not names:
        return text
    resolved = text
    for name in names:
        value = resolve_bound_value(db, name, consumer_type, consumer_id)
        resolved = resolved.replace("{{secrets/" + name + "}}", value)
    return resolved


def resolve_mapping(db: Session, mapping: dict | None, consumer_type: str, consumer_id: str) -> dict:
    if not mapping:
        return {}
    out: dict = {}
    for key, value in mapping.items():
        if isinstance(value, str):
            out[key] = resolve_text(db, value, consumer_type, consumer_id)
        else:
            out[key] = value
    return out


def provider_api_key(db: Session, provider) -> str | None:
    """The only reader of an AI provider's secret reference or stored key."""
    from app.services.encryption import decrypt_field

    reference = getattr(provider, "secret_ref", None)
    if reference:
        return resolve_for_consumer(db, reference, AI_PROVIDER, str(provider.id))
    encrypted = getattr(provider, "api_key_enc", None)
    if not encrypted:
        return None
    return decrypt_field(encrypted)
