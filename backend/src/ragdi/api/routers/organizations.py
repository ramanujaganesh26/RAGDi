"""Organization, membership, and invitation management API endpoints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import (
    AuthenticatedPrincipal,
    TenantContext,
    get_current_principal,
    require_permission,
)
from ragdi.auth.rbac import Permission
from ragdi.core.config import get_settings
from ragdi.core.database import get_db_session, set_tenant_context_async
from ragdi.core.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from ragdi.models.auth import Invitation, Membership, Organization, RoleEnum, User
from ragdi.models.knowledge import KnowledgeBase
from ragdi.schemas.auth import (
    AcceptInvitationRequest,
    CreateOrganizationRequest,
    InvitationResponse,
    InviteMemberRequest,
    MemberResponse,
    OrganizationSummary,
    UpdateMembershipRoleRequest,
    UpdateOrganizationRequest,
)
from ragdi.security.tokens import generate_opaque_token, hash_token
from ragdi.services.audit_service import record_audit_event
from ragdi.services.auth_service import _slugify, get_user_organizations
from ragdi.services.email_service import email_service

router = APIRouter(tags=["organizations"])


@router.get("/organizations", response_model=list[OrganizationSummary])
async def list_organizations(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrganizationSummary]:
    return await get_user_organizations(session, principal.user.id)


@router.post("/organizations", response_model=OrganizationSummary, status_code=201)
async def create_organization(
    payload: CreateOrganizationRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationSummary:
    org = Organization(name=payload.name.strip(), slug=_slugify(payload.name))
    session.add(org)
    await session.flush()
    await set_tenant_context_async(session, org.id)

    membership = Membership(user_id=principal.user.id, organization_id=org.id, role=RoleEnum.OWNER)
    session.add(membership)

    default_kb = KnowledgeBase(
        organization_id=org.id,
        name="General Knowledge",
        description="Default organization knowledge base",
        is_default=True,
        created_by_user_id=principal.user.id,
    )
    session.add(default_kb)
    await session.flush()

    await record_audit_event(
        session,
        organization_id=org.id,
        actor_user_id=principal.user.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
    )
    await session.commit()
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        role=RoleEnum.OWNER,
        retention_days=org.retention_days,
        created_at=org.created_at,
    )


@router.patch("/organizations/current", response_model=OrganizationSummary)
async def update_current_organization(
    payload: UpdateOrganizationRequest,
    ctx: TenantContext = Depends(require_permission(Permission.ORG_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> OrganizationSummary:
    org = ctx.organization
    if payload.name is not None:
        org.name = payload.name.strip()
    if payload.retention_days is not None:
        org.retention_days = payload.retention_days
    if payload.settings_json is not None:
        org.settings_json = payload.settings_json
    await record_audit_event(
        session,
        organization_id=org.id,
        actor_user_id=ctx.user.id,
        action="organization.updated",
        resource_type="organization",
        resource_id=str(org.id),
        ip_address=ctx.ip_address,
    )
    await session.flush()
    await session.refresh(org)
    resp = OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        role=ctx.role,
        retention_days=org.retention_days,
        created_at=org.created_at,
    )
    await session.commit()
    return resp


@router.get("/memberships", response_model=list[MemberResponse])
async def list_members(
    ctx: TenantContext = Depends(require_permission(Permission.MEMBERS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[MemberResponse]:
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.organization_id == ctx.organization.id)
            .order_by(Membership.created_at.asc())
        )
    ).all()
    return [
        MemberResponse(
            membership_id=m.id,
            user_id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=m.role,
            is_active=m.is_active,
            joined_at=m.created_at,
        )
        for m, u in rows
    ]


@router.get("/memberships/invitations", response_model=list[InvitationResponse])
async def list_invitations(
    ctx: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> list[InvitationResponse]:
    rows = (
        await session.scalars(
            select(Invitation)
            .where(Invitation.organization_id == ctx.organization.id)
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return [InvitationResponse.model_validate(inv) for inv in rows]


@router.post("/memberships/invite", status_code=201)
async def invite_member(
    payload: InviteMemberRequest,
    ctx: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    if payload.role == RoleEnum.OWNER and ctx.role != RoleEnum.OWNER:
        raise AuthorizationError("Only an organization owner can invite another owner")

    normalized_email = payload.email.strip().lower()
    raw_token = generate_opaque_token(32)
    inv = Invitation(
        organization_id=ctx.organization.id,
        email=normalized_email,
        role=payload.role,
        token_hash=hash_token(raw_token),
        invited_by_user_id=ctx.user.id,
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(inv)
    await session.flush()

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="membership.invited",
        resource_type="invitation",
        resource_id=str(inv.id),
        ip_address=ctx.ip_address,
        details={"email": normalized_email, "role": payload.role.value},
    )
    await session.commit()

    settings = get_settings()
    invite_url = f"{settings.app_base_url}/accept-invite?token={raw_token}"
    email_service.send_email(
        recipient=normalized_email,
        subject=f"Invitation to join {ctx.organization.name} on RAGDi",
        body_text=f"You have been invited as {payload.role.value}.\nAccept here: {invite_url}",
    )
    return {
        "invitation": InvitationResponse.model_validate(inv),
        "invite_token_preview": raw_token if settings.app_env in {"development", "test"} else None,
    }


@router.post("/memberships/accept-invite")
async def accept_invitation(
    payload: AcceptInvitationRequest,
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    now = datetime.now(UTC)
    inv = await session.scalar(select(Invitation).where(Invitation.token_hash == hash_token(payload.token)))
    if inv is None or inv.revoked_at is not None or inv.accepted_at is not None or inv.expires_at < now:
        raise ValidationError("Invitation is invalid or expired")
    if inv.email.lower() != principal.user.email.lower():
        raise AuthorizationError("Invitation email does not match authenticated account")

    await set_tenant_context_async(session, inv.organization_id)
    existing = await session.scalar(
        select(Membership).where(
            Membership.organization_id == inv.organization_id,
            Membership.user_id == principal.user.id,
        )
    )
    if existing is not None:
        raise ConflictError("User is already a member of this organization")

    membership = Membership(
        organization_id=inv.organization_id,
        user_id=principal.user.id,
        role=inv.role,
    )
    session.add(membership)
    inv.accepted_at = now
    await record_audit_event(
        session,
        organization_id=inv.organization_id,
        actor_user_id=principal.user.id,
        action="membership.accepted",
        resource_type="membership",
        resource_id=str(inv.id),
    )
    await session.commit()
    return {"accepted": True, "organization_id": str(inv.organization_id), "role": inv.role.value}


@router.patch("/memberships/{membership_id}", response_model=MemberResponse)
async def update_member_role(
    membership_id: uuid.UUID,
    payload: UpdateMembershipRoleRequest,
    ctx: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> MemberResponse:
    if payload.role == RoleEnum.OWNER and ctx.role != RoleEnum.OWNER:
        raise AuthorizationError("Only owners can assign the owner role")

    row = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.id == membership_id,
                Membership.organization_id == ctx.organization.id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("Membership not found")
    membership, user = row[0], row[1]
    if membership.role == RoleEnum.OWNER and ctx.role != RoleEnum.OWNER:
        raise AuthorizationError("Cannot modify an owner membership")

    membership.role = payload.role
    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="membership.role_updated",
        resource_type="membership",
        resource_id=str(membership.id),
        ip_address=ctx.ip_address,
        details={"new_role": payload.role.value},
    )
    await session.commit()
    return MemberResponse(
        membership_id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        is_active=membership.is_active,
        joined_at=membership.created_at,
    )


@router.delete("/memberships/{membership_id}")
async def remove_member(
    membership_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.MEMBERS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    membership = await session.scalar(
        select(Membership).where(
            Membership.id == membership_id,
            Membership.organization_id == ctx.organization.id,
        )
    )
    if membership is None:
        raise NotFoundError("Membership not found")
    if membership.user_id == ctx.user.id:
        raise ValidationError("Cannot remove your own active membership")
    if membership.role == RoleEnum.OWNER and ctx.role != RoleEnum.OWNER:
        raise AuthorizationError("Only an owner can remove another owner")

    await session.delete(membership)
    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="membership.removed",
        resource_type="membership",
        resource_id=str(membership_id),
        ip_address=ctx.ip_address,
    )
    await session.commit()
    return {"status": "removed"}
