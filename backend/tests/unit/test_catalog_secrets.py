"""Catalog secret names, bindings, and resolve rules."""
from __future__ import annotations

import inspect

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.catalog.models import (
    CatalogSecretBinding,
    UnifiedCatalog,
    UnifiedCatalogSchema,
    UnifiedCatalogSecret,
)
from app.catalog.secrets.errors import APP_SECRET_MISSING, CatalogSecretError, SecretExpired, SecretUnavailable
from app.catalog.secrets.reference import (
    embedded_secret_names,
    is_secret_reference,
    normalize_mapping,
    parse_secret_reference,
    validate_secret_value,
)
from app.catalog.secrets.resolve import resolve_for_consumer, resolve_mapping
from app.catalog.secrets.service import (
    attach_reference,
    create_secret,
    replace_consumer_bindings,
    update_secret,
)
from app.database import AccountBase
from app.governance.privileges import Privilege, SecurableType, validate_privilege_for_securable
from app.services.encryption import decrypt_field, encrypt_field


def test_select_is_not_applicable_to_a_secret():
    with pytest.raises(ValueError):
        validate_privilege_for_securable(Privilege.SELECT, SecurableType.SECRET)


def test_reference_accepts_bare_and_braced_names():
    assert parse_secret_reference("main.default.github_pat") == ("main", "default", "github_pat")
    assert parse_secret_reference("{{secrets/main.default.github_pat}}") == ("main", "default", "github_pat")
    assert is_secret_reference("{{secrets/main.default.github_pat}}")


def test_malformed_reference_is_rejected():
    with pytest.raises(CatalogSecretError) as caught:
        parse_secret_reference("{{secrets/scope/key}}")
    assert caught.value.detail == "Expected catalog.schema.secret"
    assert caught.value.status_code == 400


def test_empty_and_oversized_values_are_rejected():
    with pytest.raises(CatalogSecretError):
        validate_secret_value("   ")
    with pytest.raises(CatalogSecretError):
        validate_secret_value("x" * 65537)


def test_resolve_does_not_consult_permission_set():
    import app.catalog.secrets.resolve as resolve_mod
    import app.catalog.secrets.service as service_mod

    assert "PermissionSet" not in inspect.getsource(resolve_mod)
    assert "PermissionSet" not in inspect.getsource(service_mod.resolve_bound_value)


def _session():
    engine = create_engine("sqlite://")
    tables = [
        UnifiedCatalog.__table__,
        UnifiedCatalogSchema.__table__,
        UnifiedCatalogSecret.__table__,
        CatalogSecretBinding.__table__,
    ]
    AccountBase.metadata.create_all(engine, tables=tables)
    return sessionmaker(bind=engine)()


def _seed(db):
    catalog = UnifiedCatalog(name="main", created_by="owner", all_workspaces=True)
    db.add(catalog)
    db.flush()
    schema = UnifiedCatalogSchema(catalog_id=catalog.id, name="default", created_by="owner")
    db.add(schema)
    db.flush()
    secret = create_secret(
        db,
        catalog_name="main",
        schema_name="default",
        name="github_pat",
        value="ghp-secret-value",
        comment="git",
        created_by="owner",
        workspace_id="ws-1",
    )
    db.commit()
    return secret


class _Guard:
    class _Principal:
        id = "user-1"

    principal = _Principal()

    def require(self, privilege, securable):
        return None


def test_resolve_returns_the_value_only_for_the_bound_consumer():
    db = _session()
    secret = _seed(db)
    replace_consumer_bindings(
        db,
        consumer_type="app",
        consumer_id="app_1",
        workspace_id="ws-1",
        secrets=[secret],
        created_by="owner",
    )
    db.commit()
    assert resolve_for_consumer(db, "main.default.github_pat", "app", "app_1") == "ghp-secret-value"
    with pytest.raises(SecretUnavailable):
        resolve_for_consumer(db, "main.default.github_pat", "app", "app_2")


def test_rotating_the_value_changes_the_next_resolve_and_keeps_the_binding():
    db = _session()
    secret = _seed(db)
    replace_consumer_bindings(
        db,
        consumer_type="ai_provider",
        consumer_id="7",
        workspace_id="ws-1",
        secrets=[secret],
        created_by="owner",
    )
    update_secret(db, secret, value="rotated-token")
    db.commit()
    assert resolve_for_consumer(db, "{{secrets/main.default.github_pat}}", "ai_provider", "7") == "rotated-token"
    assert db.query(CatalogSecretBinding).count() == 1


def test_create_stores_ciphertext_and_attach_replaces_the_previous_binding():
    db = _session()
    secret = _seed(db)
    other = create_secret(
        db,
        catalog_name="main",
        schema_name="default",
        name="other_pat",
        value="second",
        comment=None,
        created_by="owner",
        workspace_id="ws-1",
    )
    stored = db.query(UnifiedCatalogSecret).filter_by(id=secret.id).one()
    assert stored.value_enc != "ghp-secret-value"
    assert decrypt_field(stored.value_enc) == "ghp-secret-value"
    assert "value" not in stored.__dict__ or stored.__dict__.get("value") is None
    attach_reference(
        db,
        _Guard(),
        reference="main.default.github_pat",
        consumer_type="app",
        consumer_id="app_9",
        workspace_id="ws-1",
    )
    attach_reference(
        db,
        _Guard(),
        reference="main.default.other_pat",
        consumer_type="app",
        consumer_id="app_9",
        workspace_id="ws-1",
    )
    db.commit()
    rows = db.query(CatalogSecretBinding).filter_by(consumer_id="app_9").all()
    assert len(rows) == 1
    assert rows[0].secret_id == other.id


def test_mcp_mapping_keeps_the_reference_and_resolves_it_for_the_request():
    db = _session()
    secret = _seed(db)
    stored, names = normalize_mapping({"Authorization": "Bearer {{secrets/main.default.github_pat}}"})
    assert stored["Authorization"] == "Bearer {{secrets/main.default.github_pat}}"
    assert names == ["main.default.github_pat"]
    replace_consumer_bindings(
        db,
        consumer_type="mcp_server",
        consumer_id="4",
        workspace_id="ws-1",
        secrets=[secret],
        created_by="owner",
    )
    db.commit()
    resolved = resolve_mapping(db, stored, "mcp_server", "4")
    assert resolved["Authorization"] == "Bearer ghp-secret-value"
    assert "{{secrets/" in stored["Authorization"]


def test_a_past_expiry_date_is_rejected_and_an_expired_secret_cannot_be_read():
    from datetime import date, timedelta

    db = _session()
    secret = _seed(db)
    with pytest.raises(CatalogSecretError) as caught:
        create_secret(
            db,
            catalog_name="main",
            schema_name="default",
            name="old_pat",
            value="gone",
            comment=None,
            created_by="owner",
            workspace_id="ws-1",
            expires_at=date.today() - timedelta(days=1),
        )
    assert caught.value.detail == "Expiry date must be today or later."

    secret.expires_at = date.today() - timedelta(days=1)
    replace_consumer_bindings(
        db,
        consumer_type="app",
        consumer_id="app_1",
        workspace_id="ws-1",
        secrets=[secret],
        created_by="owner",
    )
    db.commit()
    with pytest.raises(SecretExpired) as expired:
        resolve_for_consumer(db, "main.default.github_pat", "app", "app_1")
    assert expired.value.detail == "The catalog secret main.default.github_pat has expired."


def test_plaintext_that_is_a_reference_is_detected():
    assert is_secret_reference("main.default.github_pat")
    assert not is_secret_reference("sk-live-not-a-catalog-name")


def test_git_token_uses_the_reference_and_ignores_a_leftover_pat(monkeypatch):
    db = _session()
    secret = _seed(db)
    replace_consumer_bindings(
        db,
        consumer_type="app",
        consumer_id="app_1",
        workspace_id="ws-1",
        secrets=[secret],
        created_by="owner",
    )
    db.commit()

    class _App:
        id = "app_1"
        git_secret_ref = "main.default.github_pat"
        git_pat_enc = encrypt_field("leftover-pat")

    monkeypatch.setattr("app.database.AccountSessionLocal", lambda: db)
    from app.catalog.secrets.git_token import git_token_for_app

    assert git_token_for_app(_App()) == "ghp-secret-value"


def test_missing_app_binding_uses_the_clone_message(monkeypatch):
    db = _session()
    _seed(db)

    class _App:
        id = "app_missing"
        git_secret_ref = "main.default.github_pat"
        git_pat_enc = encrypt_field("leftover-pat")

    monkeypatch.setattr("app.database.AccountSessionLocal", lambda: db)
    from app.catalog.secrets.errors import AppSecretUnavailable
    from app.catalog.secrets.git_token import git_token_for_app

    with pytest.raises(AppSecretUnavailable) as caught:
        git_token_for_app(_App())
    assert str(caught.value) == APP_SECRET_MISSING
    assert "leftover-pat" not in str(caught.value)


def test_embedded_marker_must_be_three_parts():
    with pytest.raises(CatalogSecretError):
        embedded_secret_names("Bearer {{secrets/scope/key}}")
