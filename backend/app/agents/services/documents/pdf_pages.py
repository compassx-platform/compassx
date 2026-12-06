"""Read each PDF page as text, a picture, or both."""

from __future__ import annotations

import io
from dataclasses import dataclass

from app.agents.services.documents.delivery import Delivery, choose_delivery, is_content_picture
from app.agents.services.documents.image_prep import jpeg_from_bytes, to_jpeg

_PICTURE_NOTE = "[This page is a picture. Read the attached image.]"
_MIXED_NOTE = "[This page also has a picture attached. Read the image as well as the text.]"
_EMPTY_NOTE = "[No text or picture could be read from this page.]"


@dataclass(frozen=True)
class PagePicture:
    jpeg: bytes
    width: int
    height: int


@dataclass(frozen=True)
class PageView:
    number: int
    total: int
    text: str
    pictures: tuple[PagePicture, ...]
    delivery: Delivery

    @property
    def images_for_model(self) -> tuple[PagePicture, ...]:
        if self.delivery in (Delivery.VISION, Delivery.BOTH):
            return self.pictures
        return ()


def format_pdf(filename: str, pages: list[PageView]) -> str:
    total = pages[0].total if pages else 0
    summaries = []
    bodies = []
    for page in pages:
        body = _page_body(page)
        first_line = next((line.strip() for line in body.splitlines() if line.strip()), f"Page {page.number}")
        summaries.append(f"  - Page {page.number} of {total}: {first_line[:90]}")
        bodies.append(f"=== Page {page.number} of {total} ===\n{body}")
    outline = "Document Outline / Page Index:\n" + "\n".join(summaries)
    return f"[PDF Document: {filename} | Total Pages: {total}]\n{outline}\n\n" + "\n\n".join(bodies)


def read_pdf(content: bytes) -> list[PageView]:
    try:
        import pypdf
    except ImportError as exc:
        raise RuntimeError("pypdf not installed. Run: pip install pypdf") from exc

    from app.nova.services.attachment_service import _post_process_pdf_text

    reader = pypdf.PdfReader(io.BytesIO(content))
    total = len(reader.pages)
    pages: list[PageView] = []
    for index, page in enumerate(reader.pages):
        text = _page_text(page)
        text = _post_process_pdf_text(text)
        pictures = tuple(_page_pictures(page))
        delivery = choose_delivery(text, [(picture.width, picture.height) for picture in pictures])
        content_pictures = tuple(
            picture for picture in pictures if is_content_picture(picture.width, picture.height)
        )
        if delivery == Delivery.BOTH:
            shown = content_pictures
        elif delivery == Delivery.VISION:
            shown = pictures
        else:
            shown = ()
        pages.append(
            PageView(
                number=index + 1,
                total=total,
                text=text.strip(),
                pictures=shown,
                delivery=delivery,
            )
        )
    return pages


def _page_body(page: PageView) -> str:
    if page.delivery == Delivery.TEXT:
        return page.text
    if page.delivery == Delivery.VISION:
        return _PICTURE_NOTE
    if page.delivery == Delivery.BOTH:
        return f"{page.text}\n{_MIXED_NOTE}"
    return _EMPTY_NOTE


def _page_text(page) -> str:
    try:
        return page.extract_text(extraction_mode="layout") or ""
    except Exception:
        try:
            return page.extract_text() or ""
        except Exception:
            return ""


def _page_pictures(page) -> list[PagePicture]:
    try:
        images = list(page.images)
    except Exception:
        return []
    pictures: list[PagePicture] = []
    seen: set[tuple[int, int, int]] = set()
    for image in images:
        prepared = _picture_from_embedded(image)
        if prepared is None:
            continue
        key = (prepared.width, prepared.height, len(prepared.jpeg))
        if key in seen:
            continue
        seen.add(key)
        pictures.append(prepared)
    return pictures


def _picture_from_embedded(image) -> PagePicture | None:
    pil_image = getattr(image, "image", None)
    if pil_image is not None:
        try:
            width, height = pil_image.size
            jpeg = to_jpeg(pil_image)
        except Exception:
            jpeg = None
            width = height = 0
        if jpeg:
            return PagePicture(jpeg=jpeg, width=width, height=height)
    data = getattr(image, "data", None) or b""
    prepared = jpeg_from_bytes(data)
    if prepared is None:
        return None
    jpeg, width, height = prepared
    return PagePicture(jpeg=jpeg, width=width, height=height)
