"""Turn an uploaded or embedded picture into a JPEG the model can read."""

from __future__ import annotations

import io

_MAX_EDGE = 1600
_JPEG_QUALITY = 72


def open_image(data: bytes):
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
        return image
    except Exception:
        return None


def to_jpeg(image) -> bytes | None:
    try:
        from PIL import Image
    except ImportError:
        return None
    try:
        frame = image.convert("RGB")
        frame.thumbnail((_MAX_EDGE, _MAX_EDGE), Image.Resampling.LANCZOS)
        buffer = io.BytesIO()
        frame.save(buffer, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
        payload = buffer.getvalue()
        return payload or None
    except Exception:
        return None


def jpeg_from_bytes(data: bytes) -> tuple[bytes, int, int] | None:
    image = open_image(data)
    if image is None:
        return None
    width, height = image.size
    jpeg = to_jpeg(image)
    if not jpeg:
        return None
    return jpeg, width, height
