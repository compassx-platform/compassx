"""Decide how one page should be shown to the model."""

from __future__ import annotations

from enum import Enum


class Delivery(str, Enum):
    TEXT = "text"
    VISION = "vision"
    BOTH = "both"
    NONE = "none"


_MIN_TEXT_CHARS = 12
_CONTENT_IMAGE_EDGE = 150


def has_readable_text(text: str) -> bool:
    letters = sum(1 for ch in text if ch.isalnum())
    return letters >= _MIN_TEXT_CHARS


def is_content_picture(width: int, height: int) -> bool:
    """A logo or icon is not a page the model needs to see when text is already there."""
    return width >= _CONTENT_IMAGE_EDGE and height >= _CONTENT_IMAGE_EDGE


def choose_delivery(text: str, picture_sizes: list[tuple[int, int]]) -> Delivery:
    """Text, a picture, or both, based on what the page actually contains."""
    readable = has_readable_text(text)
    content_pictures = [size for size in picture_sizes if is_content_picture(*size)]
    if readable and content_pictures:
        return Delivery.BOTH
    if readable:
        return Delivery.TEXT
    if picture_sizes:
        return Delivery.VISION
    return Delivery.NONE
