import pytest
from unittest.mock import MagicMock, patch

from app.config import settings
from app.workspace.storage_resolver import (
    get_managed_storage_config,
    resolve_workspace_storage,
    ensure_default_storage_bucket,
)


def test_get_managed_storage_config_rustfs():
    with patch.object(settings, "STORAGE_BACKEND", "rustfs"), \
         patch.object(settings, "STORAGE_ENDPOINT", "http://rustfs:9000"), \
         patch.object(settings, "STORAGE_BUCKET", "compassx"), \
         patch.object(settings, "STORAGE_ACCESS_KEY", "rustfsadmin"), \
         patch.object(settings, "STORAGE_SECRET_KEY", "rustfsadmin"), \
         patch.object(settings, "STORAGE_PREFIX", ""):

        backend, config = get_managed_storage_config("engineering")
        assert backend == "rustfs"
        assert config["endpoint"] == "http://rustfs:9000"
        assert config["bucket"] == "compassx"
        assert config["access_key"] == "rustfsadmin"
        assert config["secret_key"] == "rustfsadmin"
        assert config["prefix"] == "workspaces/engineering/"


def test_resolve_workspace_storage_managed():
    workspace = MagicMock()
    workspace.slug = "default"
    workspace.storage_backend = "managed"
    workspace.storage_config = {}

    with patch.object(settings, "STORAGE_BACKEND", "rustfs"), \
         patch.object(settings, "STORAGE_BUCKET", "compassx"):
        backend, config = resolve_workspace_storage(workspace)
        assert backend == "rustfs"
        assert config["bucket"] == "compassx"
        assert config["prefix"] == "workspaces/default/"


def test_resolve_workspace_storage_custom():
    workspace = MagicMock()
    workspace.slug = "custom-ws"
    workspace.storage_backend = "s3"
    workspace.storage_config = {
        "bucket": "my-custom-bucket",
        "region": "us-west-2",
        "access_key": "custom-key",
        "secret_key": "custom-secret",
        "prefix": "custom-prefix/",
    }

    backend, config = resolve_workspace_storage(workspace)
    assert backend == "s3"
    assert config["bucket"] == "my-custom-bucket"
    assert config["prefix"] == "custom-prefix/"


def test_unknown_managed_storage_backend_raises():
    with patch.object(settings, "STORAGE_BACKEND", "disk-cache"):
        with pytest.raises(ValueError, match="Unknown storage backend"):
            get_managed_storage_config()


def test_rewrite_legacy_bundled_storage_names():
    from app.workspace.storage_resolver import rewrite_legacy_bundled_storage_names

    backend_row = MagicMock()
    backend_row.provider = "minio"
    workspace = MagicMock()
    workspace.storage_backend = "seaweedfs"

    backend_query = MagicMock()
    backend_query.filter.return_value.all.return_value = [backend_row]
    workspace_query = MagicMock()
    workspace_query.filter.return_value.all.return_value = [workspace]

    db = MagicMock()
    db.query.side_effect = [backend_query, workspace_query]

    changed = rewrite_legacy_bundled_storage_names(db)
    assert changed == 2
    assert backend_row.provider == "rustfs"
    assert workspace.storage_backend == "rustfs"
    db.commit.assert_called_once()
