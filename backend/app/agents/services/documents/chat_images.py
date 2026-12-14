"""Collect the pictures a chat turn should show the model."""

from __future__ import annotations

import base64
import logging
import os

from sqlalchemy.orm import Session

from app.agents.services.documents.image_prep import jpeg_from_bytes
from app.agents.services.documents.pdf_pages import read_pdf

logger = logging.getLogger(__name__)

_MAX_IMAGES = 10
_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "svg"}


def rag_document_path(session_id: int, document_id: int, filename: str | None) -> str:
    """Path of the saved upload. The chat can attach a picture only from this file."""
    from app.nova.services.attachment_service import STORAGE_BASE_DIR

    return os.path.join(
        STORAGE_BASE_DIR,
        "sessions",
        str(session_id),
        "rag_docs",
        str(document_id),
        filename or "file",
    )


def save_rag_document_file(
    session_id: int,
    document_id: int,
    filename: str | None,
    content: bytes,
    full_text: str,
) -> None:
    """Write the upload to disk. Raises when the file is not there afterwards."""
    from app.nova.services.attachment_service import _ensure_dir

    path = rag_document_path(session_id, document_id, filename)
    _ensure_dir(os.path.join(os.path.dirname(path), "keep"))
    if full_text:
        text_path = os.path.join(os.path.dirname(path), "full_text.txt")
        with open(text_path, "w", encoding="utf-8") as handle:
            handle.write(full_text)
    with open(path, "wb") as handle:
        handle.write(content)
    if not os.path.exists(path) or os.path.getsize(path) != len(content):
        raise OSError(f"The file was not saved: {filename or 'file'}")


def discard_rag_document_dir(session_id: int, document_id: int) -> None:
    """Remove a file that was written for a row that will not be kept."""
    import shutil

    directory = os.path.dirname(rag_document_path(session_id, document_id, "file"))
    shutil.rmtree(directory, ignore_errors=True)


def session_images(db: Session, session_id: int) -> tuple[list[dict], str]:
    """Return image parts for this turn and a note telling the model to read them."""
    parts: list[dict] = []
    labels: list[str] = []
    missing: list[str] = []
    omitted = _collect_documents(db, session_id, parts, labels, missing)
    omitted += _collect_nova_images(db, session_id, parts, labels)
    if omitted:
        labels.append("Further pictures were left off this turn. Ask for a page if you still need it.")
    return parts, _note(labels, missing)


def _collect_documents(
    db: Session,
    session_id: int,
    parts: list[dict],
    labels: list[str],
    missing: list[str],
) -> int:
    from app.models.agents import RagDocument

    omitted = 0
    documents = db.query(RagDocument).filter(RagDocument.session_id == session_id).all()
    for document in documents:
        name = document.filename or "image"
        path = rag_document_path(session_id, document.id, document.filename)
        if not os.path.exists(path):
            if _is_image(document.mime_type, document.filename):
                missing.append(name)
            continue
        with open(path, "rb") as handle:
            content = handle.read()
        if _is_pdf(document.mime_type, document.filename):
            omitted += _add_pdf(content, document.filename or "document.pdf", parts, labels)
        elif _is_image(document.mime_type, document.filename):
            omitted += _add_image(content, document.mime_type, document.filename or "image", parts, labels)
    return omitted


def _collect_nova_images(db: Session, session_id: int, parts: list[dict], labels: list[str]) -> int:
    from app.models.agents import NovaAttachment

    omitted = 0
    attachments = (
        db.query(NovaAttachment)
        .filter(NovaAttachment.session_id == session_id, NovaAttachment.status == "ready")
        .all()
    )
    for attachment in attachments:
        if attachment.delivery_mode != "multimodal_native" or not attachment.blob_path:
            continue
        if not os.path.exists(attachment.blob_path):
            continue
        with open(attachment.blob_path, "rb") as handle:
            content = handle.read()
        omitted += _add_image(content, attachment.mime_type, attachment.filename or "image", parts, labels)
    return omitted


def _add_pdf(content: bytes, filename: str, parts: list[dict], labels: list[str]) -> int:
    try:
        pages = read_pdf(content)
    except Exception:
        logger.warning("Could not read pictures from %s", filename, exc_info=True)
        return 0
    omitted = 0
    for page in pages:
        for picture in page.images_for_model:
            label = f"{filename} page {page.number}"
            omitted += _append(parts, labels, picture.jpeg, "image/jpeg", label)
    return omitted


def _add_image(
    content: bytes,
    mime_type: str | None,
    filename: str,
    parts: list[dict],
    labels: list[str],
) -> int:
    prepared = jpeg_from_bytes(content)
    if prepared is None:
        mime = mime_type if (mime_type or "").startswith("image/") else "image/png"
        return _append(parts, labels, content, mime, filename)
    jpeg, _width, _height = prepared
    return _append(parts, labels, jpeg, "image/jpeg", filename)


def _append(parts: list[dict], labels: list[str], data: bytes, mime: str, label: str) -> int:
    if len(parts) >= _MAX_IMAGES:
        return 1
    encoded = base64.b64encode(data).decode("utf-8")
    parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    labels.append(label)
    return 0


def _note(labels: list[str], missing: list[str]) -> str:
    lines: list[str] = []
    if labels:
        listed = "\n".join(f"- {label}" for label in labels)
        lines.append(
            "Pictures attached for you to read:\n"
            f"{listed}\n"
            "Read every attached picture. A page with no extracted text is a picture, not a blank page. "
            "When a page has both text and a picture, use both. A photo may contain the text itself."
        )
    if missing:
        listed = "\n".join(f"- {name}" for name in missing)
        lines.append(
            "These pictures were not saved and are not attached:\n"
            f"{listed}"
        )
    return "\n\n".join(lines)


def _extension(filename: str | None) -> str:
    if not filename or "." not in filename:
        return ""
    return filename.rsplit(".", 1)[-1].lower()


def _is_pdf(mime_type: str | None, filename: str | None) -> bool:
    return (mime_type or "") == "application/pdf" or _extension(filename) == "pdf"


def _is_image(mime_type: str | None, filename: str | None) -> bool:
    mime = mime_type or ""
    return mime.startswith("image/") or _extension(filename) in _IMAGE_EXTENSIONS
