"""Read and write files in a catalog volume.

A volume is a folder of files. These calls talk to that folder directly.
They do not start or query a SQL warehouse.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.catalog.models import UnifiedCatalog, UnifiedCatalogSchema, UnifiedCatalogVolume
from app.catalog.service import _run_async
from app.catalog.volume_manager import open_volume_manager

_MAX_TEXT_BYTES = 2_000_000


@dataclass(frozen=True)
class VolumeRef:
    id: str
    catalog_name: str
    schema_name: str
    name: str
    description: str | None

    @property
    def full_name(self) -> str:
        return f"{self.catalog_name}.{self.schema_name}.{self.name}"


def list_volumes(db: Session, name: str | None = None) -> list[VolumeRef]:
    query = _volume_query(db)
    if name and name.strip():
        query = query.filter(UnifiedCatalogVolume.name.ilike(name.strip()))
    return [_ref(volume, schema, catalog) for volume, schema, catalog in query.all()]


def resolve_volume(db: Session, volume: str) -> VolumeRef:
    target = (volume or "").strip()
    if not target:
        raise ValueError("volume is required. Pass the volume name, such as sample_data.")

    parts = target.split(".")
    query = _volume_query(db)
    if len(parts) == 3:
        catalog_name, schema_name, volume_name = parts
        query = query.filter(
            UnifiedCatalog.name == catalog_name,
            UnifiedCatalogSchema.name == schema_name,
            UnifiedCatalogVolume.name == volume_name,
        )
    else:
        query = query.filter(UnifiedCatalogVolume.name.ilike(target))

    matches = [_ref(volume, schema, catalog) for volume, schema, catalog in query.all()]
    if not matches:
        raise ValueError(f"No catalog volume named '{target}'. Call list_volumes to see the volumes that exist.")
    if len(matches) > 1:
        names = ", ".join(item.full_name for item in matches)
        raise ValueError(f"More than one volume is named '{target}'. Use the full name: {names}")
    return matches[0]


def list_volume_files(db: Session, volume: str) -> dict:
    ref = resolve_volume(db, volume)
    manager = open_volume_manager(db, ref.id)
    files = _run_async(manager.list_files(db, ref.id))
    return {
        "volume": ref.full_name,
        "files": [
            {
                "file_path": item.file_path,
                "file_name": item.file_name,
                "size_bytes": item.size_bytes,
                "content_type": item.content_type,
            }
            for item in files
        ],
    }


def write_text_file(
    db: Session,
    volume: str,
    file_name: str,
    content: str,
    sub_path: str = "",
    uploaded_by: str = "agent",
) -> dict:
    ref = resolve_volume(db, volume)
    if ".." in (sub_path or "").replace("\\", "/").split("/"):
        raise ValueError("sub_path must stay inside the volume.")
    safe_name = _file_name(file_name)
    payload = content.encode("utf-8")
    if len(payload) > _MAX_TEXT_BYTES:
        raise ValueError("The document is too large to store in one write.")
    manager = open_volume_manager(db, ref.id)
    stored = _run_async(
        manager.upload_file(
            db=db,
            volume_id=ref.id,
            file_name=safe_name,
            data=payload,
            sub_path=sub_path or "",
            uploaded_by=uploaded_by,
        )
    )
    return {
        "volume": ref.full_name,
        "file_path": stored.file_path,
        "file_name": stored.file_name,
        "size_bytes": stored.size_bytes,
        "content_type": stored.content_type,
        "storage": "catalog_volume",
    }


def read_text_file(db: Session, volume: str, file_path: str) -> dict:
    ref = resolve_volume(db, volume)
    path = (file_path or "").strip().lstrip("/")
    if not path or ".." in path.split("/"):
        raise ValueError("file_path must stay inside the volume.")
    manager = open_volume_manager(db, ref.id)
    data, content_type = _run_async(manager.download_file(db, ref.id, path))
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = ""
    return {
        "volume": ref.full_name,
        "file_path": path,
        "content_type": content_type,
        "size_bytes": len(data),
        "content": text,
    }


def _volume_query(db: Session):
    return (
        db.query(UnifiedCatalogVolume, UnifiedCatalogSchema, UnifiedCatalog)
        .join(UnifiedCatalogSchema, UnifiedCatalogVolume.schema_id == UnifiedCatalogSchema.id)
        .join(UnifiedCatalog, UnifiedCatalogSchema.catalog_id == UnifiedCatalog.id)
    )


def _ref(volume: UnifiedCatalogVolume, schema: UnifiedCatalogSchema, catalog: UnifiedCatalog) -> VolumeRef:
    return VolumeRef(
        id=volume.id,
        catalog_name=catalog.name,
        schema_name=schema.name,
        name=volume.name,
        description=volume.description,
    )


def _file_name(file_name: str) -> str:
    cleaned = (file_name or "").strip().replace("\\", "/")
    if not cleaned or cleaned.endswith("/") or "/" in cleaned or cleaned in {".", ".."}:
        raise ValueError("file_name must be one file name, such as overview.md.")
    return cleaned
