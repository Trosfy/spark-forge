"""Checks on local reference images before they are handed to a backend."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from forge.errors import ErrorCode, ForgeError

REFERENCE_IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
MAX_REFERENCE_IMAGE_BYTES = 16 * 1024 * 1024


def media_type_of(image_path: Path) -> str:
    return REFERENCE_IMAGE_MEDIA_TYPES[image_path.suffix.lower()]


def require_usable_reference_images(image_paths: Iterable[Path]) -> None:
    for image_path in image_paths:
        _require_usable(image_path)


def _require_usable(image_path: Path) -> None:
    details = {"path": str(image_path)}
    if not image_path.is_file():
        raise ForgeError(ErrorCode.REFERENCE_UNREADABLE, f"reference image not found: {image_path}", details)
    if image_path.suffix.lower() not in REFERENCE_IMAGE_MEDIA_TYPES:
        raise ForgeError(
            ErrorCode.REFERENCE_UNREADABLE,
            f"reference image must be one of {sorted(REFERENCE_IMAGE_MEDIA_TYPES)}: {image_path}",
            details,
        )
    size_bytes = image_path.stat().st_size
    if size_bytes > MAX_REFERENCE_IMAGE_BYTES:
        raise ForgeError(
            ErrorCode.REFERENCE_UNREADABLE,
            f"reference image is {size_bytes} bytes; the limit is {MAX_REFERENCE_IMAGE_BYTES}",
            details,
        )
