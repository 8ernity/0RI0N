"""Validation and helpers for image attachments on chat messages."""

from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass

from fastapi import HTTPException, status
from pydantic import BaseModel, Field

MAX_IMAGES_PER_MESSAGE = 4
MAX_IMAGE_BYTES = 6 * 1024 * 1024
MAX_TOTAL_IMAGE_BYTES = 16 * 1024 * 1024
# Base64 is about 4/3 the size of the bytes it carries.
_MAX_B64_CHARS = MAX_IMAGE_BYTES * 4 // 3 + 8

_NAME_STRIP = re.compile(r"[\x00-\x1f\\/:*?\"<>|]+")


class AttachmentIn(BaseModel):
    """One image sent with a message. ``mime_type`` is only a hint; the bytes decide the real type."""

    name: str = Field(default="image", max_length=255)
    mime_type: str = Field(default="", max_length=100)
    data_base64: str = Field(..., min_length=1, max_length=_MAX_B64_CHARS)


class AttachmentOut(BaseModel):
    id: str
    name: str
    mime_type: str
    size_bytes: int


@dataclass(frozen=True)
class ValidImage:
    name: str
    mime_type: str
    data: bytes
    data_base64: str


def sniff_image_mime(data: bytes) -> str | None:
    """Real image type from the file signature. SVG and anything else is refused."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def clean_name(name: str, fallback: str) -> str:
    cleaned = _NAME_STRIP.sub("_", name or "").strip(" ._")[:120]
    return cleaned or fallback


def validate_images(items: list[AttachmentIn]) -> list[ValidImage]:
    """Decodes and checks attachments. Raises a 4xx ``HTTPException`` with a readable reason."""
    if len(items) > MAX_IMAGES_PER_MESSAGE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"You can attach up to {MAX_IMAGES_PER_MESSAGE} images per message.",
        )
    valid: list[ValidImage] = []
    total = 0
    for index, item in enumerate(items, start=1):
        label = clean_name(item.name, f"image {index}")
        try:
            data = base64.b64decode(item.data_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f'"{label}" is not valid image data.',
            ) from None
        mime = sniff_image_mime(data)
        if mime is None:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f'"{label}" is not a supported image. Use PNG, JPEG, WebP or GIF.',
            )
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f'"{label}" is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.',
            )
        total += len(data)
        if total > MAX_TOTAL_IMAGE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"The images together are larger than {MAX_TOTAL_IMAGE_BYTES // (1024 * 1024)} MB.",
            )
        valid.append(ValidImage(name=label, mime_type=mime, data=data, data_base64=item.data_base64))
    return valid


def model_images(images: list[ValidImage]) -> list[dict[str, str]]:
    """Shape the agent runtime expects."""
    return [{"mime_type": i.mime_type, "data_base64": i.data_base64, "name": i.name} for i in images]
