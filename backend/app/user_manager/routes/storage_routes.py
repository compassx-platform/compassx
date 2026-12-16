"""Account-admin view of the deployment object store."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from app.user_manager.dependencies import require_um_account_admin
from app.user_manager.models.account_models import UmUser
from app.user_manager.storage_browser import (
    BucketNotFound,
    InvalidStoragePath,
    StoreDisabled,
    StoreUnreachable,
    build_client,
    list_bucket_names,
    list_prefix,
)

router = APIRouter(prefix="/api/um/account/storage", tags=["um-account-storage"])


class StorageBuckets(BaseModel):
    available: bool
    reason: str = ""
    buckets: list[str] = []


class StorageEntry(BaseModel):
    name: str
    kind: str
    prefix: str = ""
    key: str = ""
    size: int | None = None
    last_modified: str | None = None


class StorageListing(BaseModel):
    bucket: str
    prefix: str
    entries: list[StorageEntry]
    truncated: bool = False


@router.get("/buckets", response_model=StorageBuckets)
def get_buckets(_admin: UmUser = Depends(require_um_account_admin)) -> StorageBuckets:
    try:
        client = build_client()
        return StorageBuckets(available=True, buckets=list_bucket_names(client))
    except StoreDisabled as exc:
        return StorageBuckets(available=False, reason=exc.reason)
    except (StoreUnreachable, BucketNotFound) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The object store could not be reached.",
        ) from exc


@router.get("/objects", response_model=StorageListing)
def get_objects(
    bucket: str = Query(""),
    prefix: str = Query(""),
    _admin: UmUser = Depends(require_um_account_admin),
) -> StorageListing:
    try:
        client = build_client()
        return StorageListing(**list_prefix(client, bucket, prefix))
    except StoreDisabled as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.reason) from exc
    except InvalidStoragePath as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except BucketNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="That bucket is not on this store.")
    except StoreUnreachable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
