"""Tests for Argon2id passwords, JWT tokens, Fernet secrets, CSRF, rate limiting, and RBAC."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from ragdi.auth.rbac import Permission, has_permission
from ragdi.core.config import Settings
from ragdi.core.exceptions import AuthenticationError, RateLimitError
from ragdi.models.auth import RoleEnum
from ragdi.security.passwords import hash_password, verify_password
from ragdi.security.rate_limit import RateLimiter
from ragdi.security.tokens import (
    create_access_token,
    decode_access_token,
    decrypt_secret,
    encrypt_secret,
    generate_csrf_token,
    hash_token,
    verify_csrf_signature,
)


def test_argon2id_hashing_and_verification() -> None:
    pw = "EnterpriseSecure!2026"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


def test_jwt_create_decode_and_expiration() -> None:
    uid = uuid.uuid4()
    sid = uuid.uuid4()
    token = create_access_token(user_id=uid, email="user@acme.invalid", session_id=sid)
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid)
    assert payload["sid"] == str(sid)

    expired = create_access_token(
        user_id=uid,
        email="user@acme.invalid",
        session_id=sid,
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(expired)


def test_fernet_credential_encryption_roundtrip() -> None:
    secret = "sk-live-test-credential-12345"
    encrypted = encrypt_secret(secret)
    assert encrypted != secret
    assert decrypt_secret(encrypted) == secret
    with pytest.raises(AuthenticationError):
        decrypt_secret("corrupted-ciphertext")


def test_csrf_and_opaque_token_hashing() -> None:
    tok = generate_csrf_token("sess-123")
    assert verify_csrf_signature(tok, tok) is True
    assert verify_csrf_signature(tok, "tampered") is False
    assert len(hash_token("raw-refresh-token")) == 64


def test_rbac_permissions_matrix() -> None:
    assert has_permission(RoleEnum.OWNER, Permission.ORG_DELETE) is True
    assert has_permission(RoleEnum.ADMIN, Permission.ORG_DELETE) is False
    assert has_permission(RoleEnum.ADMIN, Permission.SEARCH_DIAGNOSTICS) is True
    assert has_permission(RoleEnum.EDITOR, Permission.DOC_UPLOAD) is True
    assert has_permission(RoleEnum.EDITOR, Permission.AUDIT_READ) is False
    assert has_permission(RoleEnum.MEMBER, Permission.CHAT_QUERY) is True
    assert has_permission(RoleEnum.MEMBER, Permission.DOC_UPLOAD) is False
    assert has_permission(RoleEnum.VIEWER, Permission.MEMBERS_READ) is False


@pytest.mark.asyncio
async def test_rate_limiter_enforces_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    from ragdi.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    limiter = RateLimiter()
    key = f"test-rl-{uuid.uuid4()}"
    await limiter.check_limit(key, limit=2, window_seconds=60)
    await limiter.check_limit(key, limit=2, window_seconds=60)
    with pytest.raises(RateLimitError):
        await limiter.check_limit(key, limit=2, window_seconds=60)
    get_settings.cache_clear()


def test_production_settings_reject_placeholder_secrets() -> None:
    from pydantic import SecretStr

    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(_env_file=None, app_env="production", jwt_secret=SecretStr("short"))  # type: ignore[call-arg]
