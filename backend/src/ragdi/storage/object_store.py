"""Private S3-compatible (MinIO/AWS S3) and local object storage abstraction."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Protocol

import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError

from ragdi.core.config import get_settings
from ragdi.core.exceptions import NotFoundError, ValidationError


class ObjectStore(Protocol):
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...
    def get_bytes(self, key: str) -> bytes: ...
    def delete_object(self, key: str) -> None: ...
    def health_check(self) -> bool: ...


def build_storage_key(
    *,
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    version_number: int,
    extension: str,
) -> str:
    """Build a collision-free, path-traversal-proof object key scoped to an organization."""
    safe_ext = "".join(ch for ch in extension.lower() if ch.isalnum())[:12] or "bin"
    return f"orgs/{organization_id}/docs/{document_id}/v{version_number}/{uuid.uuid4()}.{safe_ext}"


class S3ObjectStore:
    """S3-compatible object storage using boto3."""

    def __init__(self) -> None:
        settings = get_settings()
        self._bucket = settings.storage_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.storage_endpoint,
            region_name=settings.storage_region,
            aws_access_key_id=settings.storage_access_key,
            aws_secret_access_key=settings.storage_secret_key.get_secret_value(),
            use_ssl=settings.storage_use_ssl,
            config=BotoConfig(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self._bucket)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.ensure_bucket()
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    def get_bytes(self, key: str) -> bytes:
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            return bytes(resp["Body"].read())
        except ClientError as exc:
            raise NotFoundError(f"Stored object not found: {key}") from exc

    def delete_object(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def health_check(self) -> bool:
        try:
            self._client.head_bucket(Bucket=self._bucket)
            return True
        except Exception:
            try:
                self._client.list_buckets()
                return True
            except Exception:
                return False


class LocalObjectStore:
    """Path-confined local filesystem object store for tests and offline execution."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, key: str) -> Path:
        candidate = (self._root / key).resolve()
        if not str(candidate).startswith(str(self._root)):
            raise ValidationError("Invalid storage key path")
        return candidate

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        target = self._resolve_safe_path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        target = self._resolve_safe_path(key)
        if not target.exists():
            raise NotFoundError(f"Stored object not found: {key}")
        return target.read_bytes()

    def delete_object(self, key: str) -> None:
        target = self._resolve_safe_path(key)
        if target.exists():
            target.unlink()

    def health_check(self) -> bool:
        return self._root.exists()


_store_instance: ObjectStore | None = None


def get_object_store() -> ObjectStore:
    global _store_instance
    if _store_instance is None:
        settings = get_settings()
        if settings.storage_backend == "local":
            _store_instance = LocalObjectStore(settings.local_storage_path)
        else:
            _store_instance = S3ObjectStore()
    return _store_instance


def reset_object_store() -> None:
    global _store_instance
    _store_instance = None
