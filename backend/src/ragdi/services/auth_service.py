"""Authentication, session rotation, reuse detection, verification, and password recovery."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.core.config import get_settings
from ragdi.core.database import set_tenant_context_async
from ragdi.core.exceptions import AuthenticationError, ConflictError, ValidationError
from ragdi.models.auth import (
    AuthActionToken,
    Membership,
    Organization,
    RoleEnum,
    User,
    UserSession,
)
from ragdi.models.knowledge import KnowledgeBase
from ragdi.observability.logging import get_logger
from ragdi.schemas.auth import OrganizationSummary
from ragdi.security.passwords import hash_password, needs_rehash, verify_password
from ragdi.security.tokens import (
    create_access_token,
    generate_csrf_token,
    generate_opaque_token,
    hash_token,
)
from ragdi.services.audit_service import record_audit_event
from ragdi.services.email_service import email_service

logger = get_logger(__name__)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "org"
    return f"{base[:48]}-{uuid.uuid4().hex[:6]}"


@dataclass
class IssuedAuthSession:
    access_token: str
    refresh_token: str
    csrf_token: str
    expires_in_seconds: int
    user: User
    organizations: list[OrganizationSummary]


async def get_user_organizations(session: AsyncSession, user_id: uuid.UUID) -> list[OrganizationSummary]:
    rows = (
        await session.execute(
            select(Organization, Membership.role)
            .join(Membership, Membership.organization_id == Organization.id)
            .where(
                Membership.user_id == user_id,
                Membership.is_active.is_(True),
                Organization.is_active.is_(True),
            )
            .order_by(Organization.created_at.asc())
        )
    ).all()
    return [
        OrganizationSummary(
            id=org.id,
            name=org.name,
            slug=org.slug,
            role=role,
            retention_days=org.retention_days,
            created_at=org.created_at,
        )
        for org, role in rows
    ]


async def _issue_session_tokens(
    session: AsyncSession,
    *,
    user: User,
    ip_address: str | None,
    user_agent: str | None,
    family_id: uuid.UUID | None = None,
) -> IssuedAuthSession:
    settings = get_settings()
    raw_refresh = generate_opaque_token(48)
    refresh_hash = hash_token(raw_refresh)
    sess_family = family_id or uuid.uuid4()
    expires_at = datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days)

    user_session = UserSession(
        user_id=user.id,
        family_id=sess_family,
        refresh_token_hash=refresh_hash,
        ip_address=ip_address,
        user_agent=user_agent[:512] if user_agent else None,
        expires_at=expires_at,
    )
    session.add(user_session)
    await session.flush()

    access_token = create_access_token(
        user_id=user.id,
        email=user.email,
        session_id=user_session.id,
    )
    csrf_token = generate_csrf_token(str(user_session.id))
    orgs = await get_user_organizations(session, user.id)
    return IssuedAuthSession(
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        user=user,
        organizations=orgs,
    )


async def register_user(
    session: AsyncSession,
    *,
    email: str,
    full_name: str,
    password: str,
    organization_name: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[IssuedAuthSession, str]:
    """Register a user, optional initial organization + default KB, and email verification token."""
    normalized_email = email.strip().lower()
    existing = await session.scalar(select(User).where(User.email == normalized_email))
    if existing is not None:
        raise ConflictError("An account with this email already exists")

    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        is_active=True,
        is_email_verified=False,
    )
    session.add(user)
    await session.flush()

    if organization_name:
        org = Organization(name=organization_name.strip(), slug=_slugify(organization_name))
        session.add(org)
        await session.flush()
        await set_tenant_context_async(session, org.id)

        membership = Membership(user_id=user.id, organization_id=org.id, role=RoleEnum.OWNER)
        session.add(membership)
        default_kb = KnowledgeBase(
            organization_id=org.id,
            name="General Knowledge",
            description="Default organization knowledge base",
            is_default=True,
            created_by_user_id=user.id,
        )
        session.add(default_kb)
        await session.flush()
        await record_audit_event(
            session,
            organization_id=org.id,
            actor_user_id=user.id,
            action="organization.created",
            resource_type="organization",
            resource_id=str(org.id),
            ip_address=ip_address,
        )

    raw_verify_token = generate_opaque_token(32)
    action_token = AuthActionToken(
        user_id=user.id,
        purpose="verify_email",
        token_hash=hash_token(raw_verify_token),
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    session.add(action_token)
    await session.flush()

    settings = get_settings()
    verify_link = f"{settings.app_base_url}/verify-email?token={raw_verify_token}"
    email_service.send_email(
        recipient=user.email,
        subject="Verify your RAGDi email address",
        body_text=f"Welcome to RAGDi.\n\nVerify your email by opening:\n{verify_link}\n",
    )

    issued = await _issue_session_tokens(session, user=user, ip_address=ip_address, user_agent=user_agent)
    return issued, raw_verify_token


async def authenticate_user(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> IssuedAuthSession:
    """Authenticate email/password using Argon2id and issue session tokens."""
    normalized_email = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized_email))
    if user is None or not verify_password(password, user.password_hash):
        raise AuthenticationError("Invalid email or password")
    if not user.is_active:
        raise AuthenticationError("Account is disabled")

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = datetime.now(UTC)
    await session.flush()

    return await _issue_session_tokens(session, user=user, ip_address=ip_address, user_agent=user_agent)


async def rotate_refresh_token(
    session: AsyncSession,
    *,
    raw_refresh_token: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> IssuedAuthSession:
    """Rotate refresh token; revoke entire token family if reuse is detected."""
    token_hash = hash_token(raw_refresh_token)
    existing = await session.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
    if existing is None:
        raise AuthenticationError("Invalid refresh token", error_code="invalid_refresh_token")

    now = datetime.now(UTC)
    if existing.rotated_at is not None or existing.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family immediately!
        await session.execute(
            update(UserSession)
            .where(UserSession.family_id == existing.family_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="refresh_token_reuse_detected")
        )
        await session.commit()
        logger.warning(
            "refresh_token_reuse_detected",
            user_id=str(existing.user_id),
            family_id=str(existing.family_id),
        )
        raise AuthenticationError(
            "Refresh token reuse detected; session family revoked",
            error_code="token_reuse_detected",
        )

    if existing.expires_at < now:
        existing.revoked_at = now
        existing.revoke_reason = "expired"
        await session.flush()
        raise AuthenticationError("Refresh token expired", error_code="refresh_token_expired")

    user = await session.scalar(select(User).where(User.id == existing.user_id))
    if user is None or not user.is_active:
        raise AuthenticationError("User account inactive")

    existing.rotated_at = now
    existing.revoked_at = now
    existing.revoke_reason = "rotated"
    await session.flush()

    return await _issue_session_tokens(
        session,
        user=user,
        ip_address=ip_address,
        user_agent=user_agent,
        family_id=existing.family_id,
    )


async def revoke_session(session: AsyncSession, *, raw_refresh_token: str | None, session_id: uuid.UUID | None) -> None:
    now = datetime.now(UTC)
    if raw_refresh_token:
        token_hash = hash_token(raw_refresh_token)
        await session.execute(
            update(UserSession)
            .where(UserSession.refresh_token_hash == token_hash, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="logout")
        )
    elif session_id is not None:
        await session.execute(
            update(UserSession)
            .where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="logout")
        )


async def revoke_all_user_sessions(session: AsyncSession, *, user_id: uuid.UUID, reason: str = "logout_all") -> None:
    now = datetime.now(UTC)
    await session.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason=reason)
    )


async def verify_email_token(session: AsyncSession, *, raw_token: str) -> User:
    now = datetime.now(UTC)
    record = await session.scalar(
        select(AuthActionToken).where(
            AuthActionToken.token_hash == hash_token(raw_token),
            AuthActionToken.purpose == "verify_email",
        )
    )
    if record is None or record.consumed_at is not None or record.expires_at < now:
        raise ValidationError("Verification token is invalid or expired")

    user = await session.scalar(select(User).where(User.id == record.user_id))
    if user is None:
        raise ValidationError("User not found for verification token")

    record.consumed_at = now
    user.is_email_verified = True
    await session.flush()
    return user


async def request_password_reset(session: AsyncSession, *, email: str) -> str | None:
    normalized = email.strip().lower()
    user = await session.scalar(select(User).where(User.email == normalized))
    if user is None or not user.is_active:
        return None

    raw_token = generate_opaque_token(32)
    session.add(
        AuthActionToken(
            user_id=user.id,
            purpose="reset_password",
            token_hash=hash_token(raw_token),
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    await session.flush()

    settings = get_settings()
    reset_link = f"{settings.app_base_url}/reset-password?token={raw_token}"
    email_service.send_email(
        recipient=user.email,
        subject="Reset your RAGDi password",
        body_text=f"Reset your password by opening:\n{reset_link}\nThis link expires in 1 hour.",
    )
    return raw_token


async def reset_password_with_token(session: AsyncSession, *, raw_token: str, new_password: str) -> None:
    now = datetime.now(UTC)
    record = await session.scalar(
        select(AuthActionToken).where(
            AuthActionToken.token_hash == hash_token(raw_token),
            AuthActionToken.purpose == "reset_password",
        )
    )
    if record is None or record.consumed_at is not None or record.expires_at < now:
        raise ValidationError("Password reset token is invalid or expired")

    user = await session.scalar(select(User).where(User.id == record.user_id))
    if user is None:
        raise ValidationError("User not found")

    record.consumed_at = now
    user.password_hash = hash_password(new_password)
    await revoke_all_user_sessions(session, user_id=user.id, reason="password_reset")
    await session.flush()
