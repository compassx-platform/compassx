"""Read-only view of the deployment object store.

Lists bucket names and the folders and files inside a prefix. It does not
download, upload, or delete objects, and it does not return credentials.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any

from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings

logger = logging.getLogger(__name__)

_BUCKET_NAME = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_S3_BACKENDS = frozenset({"rustfs", "s3", "minio", "seaweedfs"})
_PAGE_LIMIT = 1000
_MAX_PAGES = 20


class StoreDisabled(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class StoreUnreachable(Exception):
    pass


class BucketNotFound(Exception):
    pass


class InvalidStoragePath(Exception):
    pass


def storage_backend() -> str:
    return (settings.STORAGE_BACKEND or "local").strip().lower()


def disabled_reason() -> str | None:
    backend = storage_backend()
    if backend == "local":
        return "This deployment keeps files on the local disk."
    if backend not in _S3_BACKENDS:
        return "This deployment does not use the S3 object store."
    if backend in {"rustfs", "minio", "seaweedfs"} and not (settings.STORAGE_ENDPOINT or "").strip():
        return "This deployment does not have an object store endpoint."
    return None


def normalize_prefix(prefix: str) -> str:
    cleaned = (prefix or "").replace("\\", "/").strip().lstrip("/")
    parts = [part for part in cleaned.split("/") if part != ""]
    if any(part == ".." for part in parts):
        raise InvalidStoragePath("That folder path is not allowed.")
    if not parts:
        return ""
    folder = "/".join(parts) + "/"
    if len(folder) > 1024:
        raise InvalidStoragePath("That folder path is too long.")
    return folder


def require_bucket_name(bucket: str) -> str:
    name = (bucket or "").strip()
    if not _BUCKET_NAME.match(name) or ".." in name:
        raise InvalidStoragePath("That bucket name is not allowed.")
    return name


def build_client():
    reason = disabled_reason()
    if reason:
        raise StoreDisabled(reason)
    kwargs: dict[str, Any] = {
        "aws_access_key_id": settings.STORAGE_ACCESS_KEY,
        "aws_secret_access_key": settings.STORAGE_SECRET_KEY,
        "region_name": settings.STORAGE_REGION or "us-east-1",
        "config": Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}),
    }
    if storage_backend() in {"rustfs", "minio", "seaweedfs"} or (settings.STORAGE_ENDPOINT or "").strip():
        kwargs["endpoint_url"] = settings.STORAGE_ENDPOINT.strip()
    import boto3

    return boto3.client("s3", **kwargs)


def list_bucket_names(client: Any) -> list[str]:
    try:
        response = client.list_buckets()
    except (BotoCoreError, ClientError) as exc:
        _raise_client_error(exc, missing_bucket=False)
    names = [
        str(item.get("Name") or "")
        for item in response.get("Buckets", [])
        if item.get("Name")
    ]
    return sorted(names)


def list_prefix(client: Any, bucket: str, prefix: str) -> dict[str, Any]:
    name = require_bucket_name(bucket)
    folder = normalize_prefix(prefix)
    folders: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    token = None
    seen_tokens: set[str] = set()
    truncated = False
    pages = 0
    try:
        while len(folders) + len(files) < _PAGE_LIMIT and pages < _MAX_PAGES:
            pages += 1
            kwargs: dict[str, Any] = {
                "Bucket": name,
                "Prefix": folder,
                "Delimiter": "/",
                "MaxKeys": min(1000, _PAGE_LIMIT - (len(folders) + len(files))),
            }
            if token:
                if token in seen_tokens:
                    truncated = True
                    break
                seen_tokens.add(token)
                kwargs["ContinuationToken"] = token
            page = client.list_objects_v2(**kwargs)
            for item in page.get("CommonPrefixes") or []:
                child = str(item.get("Prefix") or "")
                if not child.startswith(folder):
                    continue
                folders.append({
                    "name": child[len(folder):].rstrip("/") or child,
                    "kind": "folder",
                    "prefix": child,
                })
            for item in page.get("Contents") or []:
                key = str(item.get("Key") or "")
                if not key or key == folder or key.endswith("/"):
                    continue
                files.append({
                    "name": key[len(folder):] if key.startswith(folder) else key,
                    "kind": "file",
                    "key": key,
                    "size": int(item.get("Size") or 0),
                    "last_modified": _iso(item.get("LastModified")),
                })
            if not page.get("IsTruncated"):
                break
            token = page.get("NextContinuationToken")
            if not token:
                truncated = True
                break
        else:
            truncated = True
    except (BotoCoreError, ClientError) as exc:
        _raise_client_error(exc, missing_bucket=True)
    folders.sort(key=lambda item: item["name"])
    files.sort(key=lambda item: item["name"])
    entries = folders + files
    if len(entries) > _PAGE_LIMIT:
        entries = entries[:_PAGE_LIMIT]
        truncated = True
    return {
        "bucket": name,
        "prefix": folder,
        "entries": entries,
        "truncated": truncated,
    }


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return None


def _raise_client_error(exc: Exception, *, missing_bucket: bool) -> None:
    code = ""
    if isinstance(exc, ClientError):
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if missing_bucket and code == "NoSuchBucket":
            raise BucketNotFound(code) from exc
    logger.warning("object store list failed type=%s code=%s", type(exc).__name__, code or "none")
    raise StoreUnreachable("The object store could not be reached.") from exc
