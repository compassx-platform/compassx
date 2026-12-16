"""Read-only object store listing."""
import inspect
from datetime import datetime, timezone

import pytest
from botocore.exceptions import ClientError
from fastapi import HTTPException

from app.user_manager.dependencies import require_um_account_admin
from app.user_manager.routes import storage_routes
from app.user_manager.storage_browser import (
    BucketNotFound,
    InvalidStoragePath,
    StoreDisabled,
    list_bucket_names,
    list_prefix,
    normalize_prefix,
    require_bucket_name,
)
from app.user_manager import storage_browser
from app.config import settings


class FakeClient:
    def __init__(self, buckets=None, page=None, error=None):
        self.buckets = buckets or []
        self.page = page or {}
        self.error = error
        self.calls = []

    def list_buckets(self):
        if self.error:
            raise self.error
        return {"Buckets": [{"Name": name} for name in self.buckets]}

    def list_objects_v2(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.page


def test_local_storage_has_no_buckets(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    from app.user_manager.storage_browser import build_client

    with pytest.raises(StoreDisabled) as caught:
        build_client()
    assert caught.value.reason == "This deployment keeps files on the local disk."


def test_list_buckets_is_sorted():
    names = list_bucket_names(FakeClient(["mlflow-artifacts", "compassx"]))
    assert names == ["compassx", "mlflow-artifacts"]


def test_prefix_listing_splits_folders_and_files():
    moment = datetime(2026, 12, 16, 4, 30, tzinfo=timezone.utc)
    page = {
        "CommonPrefixes": [{"Prefix": "workspaces/"}],
        "Contents": [
            {"Key": "readme.txt", "Size": 12, "LastModified": moment},
            {"Key": "", "Size": 0},
        ],
        "IsTruncated": False,
    }
    client = FakeClient(page=page)
    listed = list_prefix(client, "compassx", "")
    assert listed["prefix"] == ""
    assert listed["entries"][0]["kind"] == "folder"
    assert listed["entries"][0]["prefix"] == "workspaces/"
    assert listed["entries"][1] == {
        "name": "readme.txt",
        "kind": "file",
        "key": "readme.txt",
        "size": 12,
        "last_modified": "2026-12-16T04:30:00+00:00",
    }
    assert client.calls[0]["Delimiter"] == "/"
    assert client.calls[0]["Bucket"] == "compassx"


def test_nested_prefix_hides_the_folder_marker():
    page = {
        "CommonPrefixes": [{"Prefix": "workspaces/mitarsh/"}],
        "Contents": [{"Key": "workspaces/", "Size": 0}],
        "IsTruncated": False,
    }
    listed = list_prefix(FakeClient(page=page), "compassx", "workspaces")
    assert listed["prefix"] == "workspaces/"
    assert [item["name"] for item in listed["entries"]] == ["mitarsh"]


def test_rejects_parent_segments_and_bad_bucket_names():
    with pytest.raises(InvalidStoragePath):
        normalize_prefix("workspaces/../secret")
    with pytest.raises(InvalidStoragePath):
        require_bucket_name("Not A Bucket")
    with pytest.raises(BucketNotFound):
        error = ClientError({"Error": {"Code": "NoSuchBucket", "Message": "missing"}}, "ListObjectsV2")
        list_prefix(FakeClient(error=error), "compassx", "")


def test_prefix_normalizes_slashes_and_rejects_overlong_paths():
    assert normalize_prefix("workspaces\\mitarsh") == "workspaces/mitarsh/"
    assert normalize_prefix("workspaces//mitarsh/") == "workspaces/mitarsh/"
    assert len(normalize_prefix("a" * 1023)) == 1024
    with pytest.raises(InvalidStoragePath):
        normalize_prefix("a" * 1024)


def test_oversized_page_is_cut_at_the_limit(monkeypatch):
    monkeypatch.setattr(storage_browser, "_PAGE_LIMIT", 2)
    page = {
        "Contents": [{"Key": f"f{i}.txt", "Size": 1} for i in range(5)],
        "IsTruncated": False,
    }
    listed = list_prefix(FakeClient(page=page), "compassx", "")
    assert len(listed["entries"]) == 2
    assert listed["truncated"] is True


def test_repeated_continuation_token_stops(monkeypatch):
    monkeypatch.setattr(storage_browser, "_PAGE_LIMIT", 10)

    class LoopClient:
        def __init__(self):
            self.calls = 0

        def list_objects_v2(self, **_kwargs):
            self.calls += 1
            return {"Contents": [], "IsTruncated": True, "NextContinuationToken": "same"}

    client = LoopClient()
    listed = list_prefix(client, "compassx", "")
    assert listed["truncated"] is True
    assert client.calls == 2


def _client_error(code: str, operation: str) -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "secret-endpoint-down"}}, operation)


def test_bucket_route_reports_local_disk(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    result = storage_routes.get_buckets(None)
    assert result.available is False
    assert result.reason == "This deployment keeps files on the local disk."
    assert result.buckets == []


def test_objects_route_conflicts_when_the_store_is_disabled(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    with pytest.raises(HTTPException) as caught:
        storage_routes.get_objects("compassx", "", None)
    assert caught.value.status_code == 409
    assert caught.value.detail == "This deployment keeps files on the local disk."


def test_unknown_bucket_is_not_found(monkeypatch):
    monkeypatch.setattr(storage_routes, "build_client", lambda: FakeClient(error=_client_error("NoSuchBucket", "ListObjectsV2")))
    with pytest.raises(HTTPException) as caught:
        storage_routes.get_objects("compassx", "", None)
    assert caught.value.status_code == 404
    assert caught.value.detail == "That bucket is not on this store."
    assert "secret-endpoint-down" not in str(caught.value.detail)


def test_store_404_on_bucket_list_is_unavailable(monkeypatch):
    monkeypatch.setattr(storage_routes, "build_client", lambda: FakeClient(error=_client_error("404", "ListBuckets")))
    with pytest.raises(HTTPException) as caught:
        storage_routes.get_buckets(None)
    assert caught.value.status_code == 503
    assert caught.value.detail == "The object store could not be reached."
    assert "secret-endpoint-down" not in str(caught.value.detail)


def test_generic_object_error_hides_the_client_message(monkeypatch):
    monkeypatch.setattr(storage_routes, "build_client", lambda: FakeClient(error=_client_error("InternalError", "ListObjectsV2")))
    with pytest.raises(HTTPException) as caught:
        storage_routes.get_objects("compassx", "", None)
    assert caught.value.status_code == 503
    assert caught.value.detail == "The object store could not be reached."
    assert "secret-endpoint-down" not in str(caught.value.detail)


def test_bad_bucket_and_prefix_are_rejected(monkeypatch):
    monkeypatch.setattr(storage_routes, "build_client", lambda: FakeClient())
    with pytest.raises(HTTPException) as caught:
        storage_routes.get_objects("Not A Bucket", "workspaces/../secret", None)
    assert caught.value.status_code == 400


def test_routes_require_an_account_admin():
    for endpoint in (storage_routes.get_buckets, storage_routes.get_objects):
        dependency = inspect.signature(endpoint).parameters["_admin"].default.dependency
        assert dependency is require_um_account_admin


@pytest.mark.parametrize("role", ["billing_admin", "account_viewer", None])
def test_account_gate_rejects_other_roles(monkeypatch, role):
    monkeypatch.setattr(
        "app.user_manager.dependencies.get_effective_account_role",
        lambda *_args, **_kwargs: role,
    )

    class _User:
        id = "user"
        account_id = "account"

    with pytest.raises(HTTPException) as caught:
        require_um_account_admin(_User(), object())
    assert caught.value.status_code == 403
    assert caught.value.detail == "Account admin required"
