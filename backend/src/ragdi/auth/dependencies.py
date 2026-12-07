"""FastAPI dependencies for authentication, CSRF checks, RBAC, and tenant RLS binding."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.rbac import Permission, has_permission
from ragdi.core.database import get_db_session, set_tenant_context_async
from ragdi.core.exceptions import AuthenticationError, AuthorizationError
from ragdi.models.auth import Membership, Organization, RoleEnum, User, UserSession
from ragdi.models.knowledge import KnowledgeBase, KnowledgeBasePermission
from ragdi.observability.logging import org_id_var
from ragdi.security.tokens import decode_access_token, verify_csrf_signature

bearer_scheme = HTTPBearer(auto_error=False)

CSRF_COOKIE_NAME = "ragdi_csrf"
REFRESH_COOKIE_NAME = "ragdi_refresh"


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    user: User
    session_id: uuid.UUID


@dataclass(frozen=True)
class TenantContext:
    user: User
    organization: Organization
    membership: Membership
    role: RoleEnum
    session_id: uuid.UUID
    ip_address: str | None


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db_session),
) -> AuthenticatedPrincipal:
    """Validate Bearer JWT access token and ensure user and session remain active."""
    if credentials is None or not credentials.credentials:
        raise AuthenticationError("Missing bearer access token")

    payload = decode_access_token(credentials.credentials)
    user_id = uuid.UUID(str(payload["sub"]))
    session_id = uuid.UUID(str(payload["sid"]))

    user = await session.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise AuthenticationError("User account is inactive or missing")

    user_session = await session.scalar(select(UserSession).where(UserSession.id == session_id))
    if user_session is None or user_session.revoked_at is not None:
        raise AuthenticationError("Session has been revoked", error_code="session_revoked")

    return AuthenticatedPrincipal(user=user, session_id=session_id)


async def get_tenant_context(
    request: Request,
    x_organization_id: str | None = Header(default=None, alias="X-Organization-ID"),
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> TenantContext:
    """Resolve active organization membership and bind PostgreSQL RLS context."""
    org_id: uuid.UUID | None = None
    if x_organization_id:
        try:
            org_id = uuid.UUID(x_organization_id)
        except ValueError as exc:
            raise AuthorizationError("Invalid X-Organization-ID header") from exc

    stmt = (
        select(Membership, Organization)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(
            Membership.user_id == principal.user.id,
            Membership.is_active.is_(True),
            Organization.is_active.is_(True),
        )
    )
    if org_id is not None:
        stmt = stmt.where(Membership.organization_id == org_id)
    else:
        stmt = stmt.order_by(Membership.created_at.asc()).limit(1)

    row = (await session.execute(stmt)).first()
    if row is None:
        raise AuthorizationError("No active organization membership found")

    membership, organization = row[0], row[1]
    await set_tenant_context_async(session, organization.id)
    org_id_var.set(str(organization.id))

    client_ip = request.client.host if request.client else None
    return TenantContext(
        user=principal.user,
        organization=organization,
        membership=membership,
        role=membership.role,
        session_id=principal.session_id,
        ip_address=client_ip,
    )


def require_permission(
    permission: Permission,
) -> Callable[[TenantContext], Coroutine[Any, Any, TenantContext]]:
    """FastAPI dependency enforcing an organization RBAC permission."""

    async def _dependency(ctx: TenantContext = Depends(get_tenant_context)) -> TenantContext:
        if not has_permission(ctx.role, permission):
            raise AuthorizationError(f"Role '{ctx.role.value}' lacks required permission '{permission.value}'")
        return ctx

    return _dependency


def verify_csrf(request: Request) -> None:
    """Verify double-submit CSRF cookie and header for cookie-authenticated endpoints."""
    csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
    csrf_header = request.headers.get("X-CSRF-Token", "")
    if not verify_csrf_signature(csrf_cookie, csrf_header):
        raise AuthorizationError("CSRF validation failed", error_code="csrf_invalid")


async def get_authorized_kb_ids(
    session: AsyncSession,
    ctx: TenantContext,
    requested_kb_ids: list[uuid.UUID] | None = None,
) -> list[uuid.UUID]:
    """Return knowledge base IDs within the active tenant that the user is authorized to read."""
    all_kbs = (
        await session.scalars(select(KnowledgeBase).where(KnowledgeBase.organization_id == ctx.organization.id))
    ).all()

    if ctx.role in {RoleEnum.OWNER, RoleEnum.ADMIN}:
        allowed = [kb.id for kb in all_kbs]
    else:
        restricted_ids = [kb.id for kb in all_kbs if kb.is_restricted]
        explicit_perms: dict[uuid.UUID, RoleEnum] = {}
        if restricted_ids:
            perm_rows = (
                await session.scalars(
                    select(KnowledgeBasePermission).where(
                        KnowledgeBasePermission.organization_id == ctx.organization.id,
                        KnowledgeBasePermission.user_id == ctx.user.id,
                        KnowledgeBasePermission.knowledge_base_id.in_(restricted_ids),
                    )
                )
            ).all()
            explicit_perms = {p.knowledge_base_id: p.role for p in perm_rows}

        allowed = [kb.id for kb in all_kbs if (not kb.is_restricted or kb.id in explicit_perms)]

    if requested_kb_ids is not None:
        allowed_set = set(allowed)
        unauthorized = [kb_id for kb_id in requested_kb_ids if kb_id not in allowed_set]
        if unauthorized:
            raise AuthorizationError("Access denied to one or more requested knowledge bases")
        return requested_kb_ids
    return allowed
