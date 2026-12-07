"""JWT access tokens, opaque refresh/action tokens, SHA-256 hashing, and Fernet credential encryption."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken

from ragdi.core.config import get_settings
from ragdi.core.exceptions import AuthenticationError


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    session_id: uuid.UUID,
    expires_delta: timedelta | None = None,
) -> str:
    """Mint a short-lived signed JWT access token."""
    settings = get_settings()
    now = datetime.now(UTC)
    exp = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload = {
        "sub": str(user_id),
        "email": email,
        "sid": str(session_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    return jwt.encode(
        payload,
        settings.jwt_secret.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any]:
    """Validate and decode a JWT access token."""
    settings = get_settings()
    try:
        payload: dict[str, Any] = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token expired", error_code="token_expired") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid access token", error_code="invalid_token") from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise AuthenticationError("Malformed access token", error_code="invalid_token")
    return payload


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically random token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of a raw refresh/action/invitation token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token(session_id: str) -> str:
    """Generate an HMAC-bound CSRF token tied to the current session identifier."""
    settings = get_settings()
    nonce = secrets.token_urlsafe(16)
    mac = hmac.new(
        settings.csrf_secret.get_secret_value().encode("utf-8"),
        f"{session_id}:{nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{mac}"


def verify_csrf_signature(csrf_cookie: str, csrf_header: str) -> bool:
    """Constant-time double-submit CSRF verification."""
    if not csrf_cookie or not csrf_header:
        return False
    return hmac.compare_digest(csrf_cookie, csrf_header)


def _get_fernet() -> Fernet:
    settings = get_settings()
    raw_key = settings.credentials_encryption_key.get_secret_value().encode("ascii")
    return Fernet(raw_key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt an external provider API key for database storage."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a stored provider API key."""
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise AuthenticationError("Unable to decrypt provider credential") from exc
