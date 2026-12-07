"""Knowledge base, collection, and KB-level permission endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import TenantContext, get_authorized_kb_ids, require_permission
from ragdi.auth.rbac import Permission
from ragdi.core.database import get_db_session
from ragdi.core.exceptions import ConflictError, NotFoundError
from ragdi.models.auth import User
from ragdi.models.knowledge import Collection, Document, KnowledgeBase, KnowledgeBasePermission
from ragdi.schemas.api import (
    CollectionCreate,
    CollectionResponse,
    KBPermissionResponse,
    KBPermissionUpsert,
    KnowledgeBaseCreate,
    KnowledgeBaseResponse,
    KnowledgeBaseUpdate,
)
from ragdi.services.audit_service import record_audit_event

router = APIRouter(tags=["knowledge-bases"])


@router.get("/knowledge-bases", response_model=list[KnowledgeBaseResponse])
async def list_knowledge_bases(
    ctx: TenantContext = Depends(require_permission(Permission.KB_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeBaseResponse]:
    allowed_ids = await get_authorized_kb_ids(session, ctx)
    if not allowed_ids:
        return []

    kbs = (
        await session.scalars(
            select(KnowledgeBase)
            .where(
                KnowledgeBase.organization_id == ctx.organization.id,
                KnowledgeBase.id.in_(allowed_ids),
            )
            .order_by(KnowledgeBase.is_default.desc(), KnowledgeBase.name.asc())
        )
    ).all()

    counts_rows = (
        await session.execute(
            select(Document.knowledge_base_id, func.count(Document.id))
            .where(
                Document.organization_id == ctx.organization.id,
                Document.deleted_at.is_(None),
                Document.knowledge_base_id.in_(allowed_ids),
            )
            .group_by(Document.knowledge_base_id)
        )
    ).all()
    counts = {row[0]: int(row[1]) for row in counts_rows}

    return [
        KnowledgeBaseResponse(
            id=kb.id,
            organization_id=kb.organization_id,
            name=kb.name,
            description=kb.description,
            is_default=kb.is_default,
            is_restricted=kb.is_restricted,
            document_count=counts.get(kb.id, 0),
            created_at=kb.created_at,
            updated_at=kb.updated_at,
        )
        for kb in kbs
    ]


@router.post("/knowledge-bases", response_model=KnowledgeBaseResponse, status_code=201)
async def create_knowledge_base(
    payload: KnowledgeBaseCreate,
    ctx: TenantContext = Depends(require_permission(Permission.KB_CREATE)),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeBaseResponse:
    existing = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.organization_id == ctx.organization.id,
            KnowledgeBase.name == payload.name.strip(),
        )
    )
    if existing is not None:
        raise ConflictError("A knowledge base with this name already exists")

    kb = KnowledgeBase(
        organization_id=ctx.organization.id,
        name=payload.name.strip(),
        description=payload.description,
        is_restricted=payload.is_restricted,
        created_by_user_id=ctx.user.id,
    )
    session.add(kb)
    await session.flush()

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="knowledge_base.created",
        resource_type="knowledge_base",
        resource_id=str(kb.id),
        ip_address=ctx.ip_address,
    )
    await session.commit()
    return KnowledgeBaseResponse(
        id=kb.id,
        organization_id=kb.organization_id,
        name=kb.name,
        description=kb.description,
        is_default=kb.is_default,
        is_restricted=kb.is_restricted,
        document_count=0,
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )


@router.patch("/knowledge-bases/{kb_id}", response_model=KnowledgeBaseResponse)
async def update_knowledge_base(
    kb_id: uuid.UUID,
    payload: KnowledgeBaseUpdate,
    ctx: TenantContext = Depends(require_permission(Permission.KB_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> KnowledgeBaseResponse:
    kb = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.organization_id == ctx.organization.id,
        )
    )
    if kb is None:
        raise NotFoundError("Knowledge base not found")

    if payload.name is not None:
        kb.name = payload.name.strip()
    if payload.description is not None:
        kb.description = payload.description
    if payload.is_restricted is not None:
        kb.is_restricted = payload.is_restricted

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="knowledge_base.updated",
        resource_type="knowledge_base",
        resource_id=str(kb.id),
        ip_address=ctx.ip_address,
    )
    await session.flush()
    await session.refresh(kb)

    doc_count = await session.scalar(
        select(func.count(Document.id)).where(
            Document.organization_id == ctx.organization.id,
            Document.knowledge_base_id == kb.id,
            Document.deleted_at.is_(None),
        )
    )
    resp = KnowledgeBaseResponse(
        id=kb.id,
        organization_id=kb.organization_id,
        name=kb.name,
        description=kb.description,
        is_default=kb.is_default,
        is_restricted=kb.is_restricted,
        document_count=int(doc_count or 0),
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )
    await session.commit()
    return resp


@router.delete("/knowledge-bases/{kb_id}")
async def delete_knowledge_base(
    kb_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.KB_DELETE)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    kb = await session.scalar(
        select(KnowledgeBase).where(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.organization_id == ctx.organization.id,
        )
    )
    if kb is None:
        raise NotFoundError("Knowledge base not found")
    await session.delete(kb)
    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="knowledge_base.deleted",
        resource_type="knowledge_base",
        resource_id=str(kb_id),
        ip_address=ctx.ip_address,
    )
    await session.commit()
    return {"status": "deleted"}


@router.get("/knowledge-bases/{kb_id}/permissions", response_model=list[KBPermissionResponse])
async def list_kb_permissions(
    kb_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.KB_PERMISSIONS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> list[KBPermissionResponse]:
    rows = (
        await session.execute(
            select(KnowledgeBasePermission, User)
            .join(User, User.id == KnowledgeBasePermission.user_id)
            .where(
                KnowledgeBasePermission.organization_id == ctx.organization.id,
                KnowledgeBasePermission.knowledge_base_id == kb_id,
            )
        )
    ).all()
    return [
        KBPermissionResponse(
            id=perm.id,
            knowledge_base_id=perm.knowledge_base_id,
            user_id=user.id,
            user_email=user.email,
            user_name=user.full_name,
            role=perm.role,
        )
        for perm, user in rows
    ]


@router.post("/knowledge-bases/{kb_id}/permissions", response_model=KBPermissionResponse, status_code=201)
async def upsert_kb_permission(
    kb_id: uuid.UUID,
    payload: KBPermissionUpsert,
    ctx: TenantContext = Depends(require_permission(Permission.KB_PERMISSIONS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> KBPermissionResponse:
    kb = await session.scalar(
        select(KnowledgeBase).where(KnowledgeBase.id == kb_id, KnowledgeBase.organization_id == ctx.organization.id)
    )
    if kb is None:
        raise NotFoundError("Knowledge base not found")
    user = await session.scalar(select(User).where(User.id == payload.user_id))
    if user is None:
        raise NotFoundError("User not found")

    perm = await session.scalar(
        select(KnowledgeBasePermission).where(
            KnowledgeBasePermission.organization_id == ctx.organization.id,
            KnowledgeBasePermission.knowledge_base_id == kb_id,
            KnowledgeBasePermission.user_id == payload.user_id,
        )
    )
    if perm is None:
        perm = KnowledgeBasePermission(
            organization_id=ctx.organization.id,
            knowledge_base_id=kb_id,
            user_id=payload.user_id,
            role=payload.role,
        )
        session.add(perm)
    else:
        perm.role = payload.role
    await session.flush()

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="knowledge_base.permission_updated",
        resource_type="knowledge_base",
        resource_id=str(kb_id),
        ip_address=ctx.ip_address,
        details={"target_user_id": str(payload.user_id), "role": payload.role.value},
    )
    await session.commit()
    return KBPermissionResponse(
        id=perm.id,
        knowledge_base_id=perm.knowledge_base_id,
        user_id=user.id,
        user_email=user.email,
        user_name=user.full_name,
        role=perm.role,
    )


@router.get("/collections", response_model=list[CollectionResponse])
async def list_collections(
    knowledge_base_id: uuid.UUID | None = Query(default=None),
    ctx: TenantContext = Depends(require_permission(Permission.KB_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[CollectionResponse]:
    allowed_ids = await get_authorized_kb_ids(session, ctx, [knowledge_base_id] if knowledge_base_id else None)
    if not allowed_ids:
        return []
    rows = (
        await session.scalars(
            select(Collection)
            .where(
                Collection.organization_id == ctx.organization.id,
                Collection.knowledge_base_id.in_(allowed_ids),
            )
            .order_by(Collection.name.asc())
        )
    ).all()
    return [CollectionResponse.model_validate(c) for c in rows]


@router.post("/collections", response_model=CollectionResponse, status_code=201)
async def create_collection(
    payload: CollectionCreate,
    ctx: TenantContext = Depends(require_permission(Permission.KB_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> CollectionResponse:
    await get_authorized_kb_ids(session, ctx, [payload.knowledge_base_id])
    col = Collection(
        organization_id=ctx.organization.id,
        knowledge_base_id=payload.knowledge_base_id,
        parent_id=payload.parent_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    session.add(col)
    await session.flush()
    await session.refresh(col)
    resp = CollectionResponse.model_validate(col)
    await session.commit()
    return resp


@router.delete("/collections/{collection_id}")
async def delete_collection(
    collection_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.KB_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    col = await session.scalar(
        select(Collection).where(
            Collection.id == collection_id,
            Collection.organization_id == ctx.organization.id,
        )
    )
    if col is None:
        raise NotFoundError("Collection not found")
    await session.delete(col)
    await session.commit()
    return {"status": "deleted"}
