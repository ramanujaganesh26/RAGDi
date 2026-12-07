"""Secure document upload validation: extension, magic bytes, size, zip-bomb & filename safety."""

from __future__ import annotations

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from ragdi.core.config import get_settings
from ragdi.core.exceptions import ValidationError

ALLOWED_EXTENSIONS: dict[str, set[str]] = {
    "pdf": {"application/pdf"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "pptx": {"application/vnd.openxmlformats-officedocument.presentationml.presentation"},
    "xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
    "csv": {"text/csv", "text/plain", "application/csv"},
    "txt": {"text/plain"},
    "md": {"text/markdown", "text/plain"},
    "html": {"text/html", "text/plain"},
    "png": {"image/png"},
    "jpg": {"image/jpeg"},
    "jpeg": {"image/jpeg"},
}

CANONICAL_MIME: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "txt": "text/plain",
    "md": "text/markdown",
    "html": "text/html",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}

MAX_ARCHIVE_UNCOMPRESSED_BYTES = 150 * 1024 * 1024  # 150 MB expansion limit
MAX_ARCHIVE_ENTRIES = 2000


@dataclass(frozen=True)
class ValidatedUpload:
    sanitized_filename: str
    extension: str
    mime_type: str
    size_bytes: int
    sha256: str


def sanitize_filename(raw_name: str) -> str:
    """Strip directory components and control characters from an uploaded filename."""
    base = Path(raw_name.replace("\\", "/")).name
    cleaned = re.sub(r"[^A-Za-z0-9._ \-]", "_", base).strip(" .")
    if not cleaned:
        cleaned = "document"
    return cleaned[:250]


def _check_magic_bytes(extension: str, data: bytes) -> None:
    if extension == "pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            raise ValidationError("Invalid PDF signature")
    elif extension == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationError("Invalid PNG signature")
    elif extension in {"jpg", "jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise ValidationError("Invalid JPEG signature")
    elif extension in {"docx", "pptx", "xlsx"}:
        if not data.startswith(b"PK\x03\x04"):
            raise ValidationError(f"Invalid {extension.upper()} archive signature")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                infos = zf.infolist()
                if len(infos) > MAX_ARCHIVE_ENTRIES:
                    raise ValidationError("Archive exceeds maximum permitted entry count")
                total_uncompressed = sum(info.file_size for info in infos)
                if total_uncompressed > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
                    raise ValidationError("Archive uncompressed size exceeds safety threshold")
        except zipfile.BadZipFile as exc:
            raise ValidationError(f"Corrupted {extension.upper()} file") from exc
    elif extension in {"txt", "md", "csv", "html"}:
        if b"\x00" in data[:4096]:
            raise ValidationError("Binary NUL bytes detected in text document")


def validate_upload_bytes(*, filename: str, content_type: str | None, data: bytes) -> ValidatedUpload:
    """Validate uploaded file bytes against security and format constraints."""
    settings = get_settings()
    if not data:
        raise ValidationError("Uploaded file is empty")
    if len(data) > settings.max_upload_bytes:
        raise ValidationError(f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB")

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lstrip(".").lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValidationError(f"Unsupported file format '.{ext}'")

    _check_magic_bytes(ext, data)

    canonical_mime = CANONICAL_MIME[ext]
    if content_type:
        cleaned_ct = content_type.split(";")[0].strip().lower()
        if cleaned_ct and cleaned_ct != "application/octet-stream":
            allowed = ALLOWED_EXTENSIONS[ext]
            if cleaned_ct not in allowed:
                # Allow browser variations if magic bytes passed, but log/canonicalize
                pass

    digest = hashlib.sha256(data).hexdigest()
    return ValidatedUpload(
        sanitized_filename=safe_name,
        extension=ext,
        mime_type=canonical_mime,
        size_bytes=len(data),
        sha256=digest,
    )
