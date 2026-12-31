"""Catalog UI uploads must store a non-empty principal identity on volume files."""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from app.catalog.routes import create_volume_directory, upload_volume_file
from app.storage.models import FileInfo


def _file_info(name: str) -> FileInfo:
    return FileInfo(
        file_path=name,
        file_name=name,
        size_bytes=3,
        content_type="text/csv",
        last_modified=datetime.now(timezone.utc),
    )


def _guard() -> MagicMock:
    guard = MagicMock()
    guard.require.return_value = None
    return guard


def test_upload_volume_file_stores_principal_id_when_email_is_empty(monkeypatch):
    stored: dict = {}

    class Manager:
        async def upload_file(self, **kwargs):
            stored.update(kwargs)
            return _file_info(kwargs["file_name"])

    monkeypatch.setattr("app.catalog.routes._volume_securable", lambda db, volume_id: object())
    monkeypatch.setattr("app.catalog.routes._get_volume_manager", lambda db, volume_id: Manager())

    upload = MagicMock()
    upload.filename = "notes.csv"
    upload.read = AsyncMock(return_value=b"a,b")
    user = {"id": "u1", "sub": "u1", "email": ""}

    asyncio.run(upload_volume_file("vol-1", upload, db=object(), user=user, guard=_guard()))

    assert stored["uploaded_by"] == "u1"


def test_create_volume_directory_stores_principal_id_when_email_is_empty(monkeypatch):
    stored: dict = {}

    class Manager:
        async def create_directory(self, **kwargs):
            stored.update(kwargs)
            return _file_info(kwargs["dir_name"])

    monkeypatch.setattr("app.catalog.routes._volume_securable", lambda db, volume_id: object())
    monkeypatch.setattr("app.catalog.routes._get_volume_manager", lambda db, volume_id: Manager())

    user = {"id": "u1", "sub": "u1", "email": ""}
    asyncio.run(create_volume_directory("vol-1", "reports", db=object(), user=user, guard=_guard()))

    assert stored["uploaded_by"] == "u1"
