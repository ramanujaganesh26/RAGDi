"""Document management, versioning, secure preview/download, chunk inspector, and ingestion job routes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import TenantContext, get_authorized_kb_ids, require_permission
from ragdi.auth.rbac import Permission
from ragdi.core.config import get_settings
from ragdi.core.database import get_db_session, sync_db_session
from ragdi.core.exceptions import NotFoundError
from ragdi.ingestion.pipelines.ingest import process_document_version
from ragdi.ingestion.validation import validate_upload_bytes
from ragdi.models.knowledge import (
    Document,
    DocumentChunk,
    DocumentStatusEnum,
    DocumentVersion,
    IngestionJob,
)
from ragdi.observability.logging import get_logger
from ragdi.schemas.api import (
    DocumentChunkResponse,
    DocumentResponse,
    DocumentUpdateRequest,
    DocumentVersionResponse,
    IngestionJobResponse,
)
from ragdi.services.audit_service import record_audit_event
from ragdi.storage.object_store import build_storage_key, get_object_store

router = APIRouter(tags=["documents"])
logger = get_logger(__name__)


def _dispatch_ingestion_job(
    background_tasks: BackgroundTasks,
    *,
    organization_id: uuid.UUID,
    document_version_id: uuid.UUID,
    job_id: uuid.UUID,
) -> str:
    """Queue Celery worker task if broker available, otherwise execute in FastAPI background task."""
    settings = get_settings()
    if settings.app_env != "test":
        try:
            from ragdi.workers.tasks import ingest_document_version_task

            async_result = ingest_document_version_task.delay(
                str(organization_id),
                str(document_version_id),
                str(job_id),
            )
            return str(async_result.id)
        except Exception as exc:
            logger.warning("celery_dispatch_fallback_background", error=str(exc))

    def _run_sync() -> None:
        with sync_db_session() as sync_sess:
            process_document_version(
                sync_sess,
                organization_id=organization_id,
                document_version_id=document_version_id,
                job_id=job_id,
            )

    background_tasks.add_task(_run_sync)
    return f"local-{job_id}"


@router.get("/documents", response_model=list[DocumentResponse])
async def list_documents(
    knowledge_base_id: uuid.UUID | None = Query(default=None),
    collection_id: uuid.UUID | None = Query(default=None),
    status: DocumentStatusEnum | None = Query(default=None),
    file_extension: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentResponse]:
    allowed_kbs = await get_authorized_kb_ids(session, ctx, [knowledge_base_id] if knowledge_base_id else None)
    if not allowed_kbs:
        return []

    stmt = select(Document).where(
        Document.organization_id == ctx.organization.id,
        Document.deleted_at.is_(None),
        Document.knowledge_base_id.in_(allowed_kbs),
    )
    if collection_id is not None:
        stmt = stmt.where(Document.collection_id == collection_id)
    if status is not None:
        stmt = stmt.where(Document.status == status)
    if file_extension is not None:
        stmt = stmt.where(Document.file_extension == file_extension.lower().lstrip("."))
    if q:
        stmt = stmt.where(Document.title.ilike(f"%{q.strip()}%"))

    rows = (await session.scalars(stmt.order_by(Document.updated_at.desc()).offset(offset).limit(limit))).all()
    return [DocumentResponse.model_validate(d) for d in rows]


@router.post("/documents/upload", response_model=list[DocumentResponse], status_code=201)
async def upload_documents(
    background_tasks: BackgroundTasks,
    knowledge_base_id: uuid.UUID = Form(...),
    collection_id: uuid.UUID | None = Form(default=None),
    tags: str = Form(default=""),
    files: list[UploadFile] = File(...),
    ctx: TenantContext = Depends(require_permission(Permission.DOC_UPLOAD)),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentResponse]:
    await get_authorized_kb_ids(session, ctx, [knowledge_base_id])
    parsed_tags = [t.strip() for t in tags.split(",") if t.strip()]
    store = get_object_store()
    created_docs: list[DocumentResponse] = []

    for upload in files:
        raw_bytes = await upload.read()
        validated = validate_upload_bytes(
            filename=upload.filename or "document.txt",
            content_type=upload.content_type,
            data=raw_bytes,
        )

        # Check duplicate by content hash or same filename in KB for versioning
        existing_same_name = await session.scalar(
            select(Document).where(
                Document.organization_id == ctx.organization.id,
                Document.knowledge_base_id == knowledge_base_id,
                Document.filename == validated.sanitized_filename,
                Document.deleted_at.is_(None),
            )
        )

        if existing_same_name is not None:
            doc = existing_same_name
            next_version = doc.current_version_number + 1
            if doc.content_sha256 == validated.sha256:
                created_docs.append(DocumentResponse.model_validate(doc))
                continue
            doc.content_sha256 = validated.sha256
            doc.file_size_bytes = validated.size_bytes
            doc.status = DocumentStatusEnum.QUEUED
            doc.current_version_number = next_version
        else:
            next_version = 1
            doc = Document(
                organization_id=ctx.organization.id,
                knowledge_base_id=knowledge_base_id,
                collection_id=collection_id,
                title=validated.sanitized_filename,
                filename=validated.sanitized_filename,
                mime_type=validated.mime_type,
                file_extension=validated.extension,
                file_size_bytes=validated.size_bytes,
                content_sha256=validated.sha256,
                status=DocumentStatusEnum.QUEUED,
                current_version_number=1,
                tags=parsed_tags,
                uploaded_by_user_id=ctx.user.id,
            )
            session.add(doc)
            await session.flush()

        storage_key = build_storage_key(
            organization_id=ctx.organization.id,
            document_id=doc.id,
            version_number=next_version,
            extension=validated.extension,
        )
        store.put_bytes(storage_key, raw_bytes, validated.mime_type)

        version = DocumentVersion(
            organization_id=ctx.organization.id,
            document_id=doc.id,
            version_number=next_version,
            storage_key=storage_key,
            content_sha256=validated.sha256,
            file_size_bytes=validated.size_bytes,
            status=DocumentStatusEnum.QUEUED,
        )
        session.add(version)
        await session.flush()

        job = IngestionJob(
            organization_id=ctx.organization.id,
            document_id=doc.id,
            document_version_id=version.id,
            status=DocumentStatusEnum.QUEUED,
        )
        session.add(job)
        await session.flush()

        await record_audit_event(
            session,
            organization_id=ctx.organization.id,
            actor_user_id=ctx.user.id,
            action="document.uploaded",
            resource_type="document",
            resource_id=str(doc.id),
            ip_address=ctx.ip_address,
            details={"filename": doc.filename, "version": next_version, "sha256": doc.content_sha256},
        )
        await session.flush()
        await session.refresh(doc)
        doc_resp = DocumentResponse.model_validate(doc)
        await session.commit()

        task_id = _dispatch_ingestion_job(
            background_tasks,
            organization_id=ctx.organization.id,
            document_version_id=version.id,
            job_id=job.id,
        )
        from ragdi.core.database import set_tenant_context_async

        await set_tenant_context_async(session, ctx.organization.id)
        job.celery_task_id = task_id
        await session.commit()
        created_docs.append(doc_resp)

    return created_docs


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    await get_authorized_kb_ids(session, ctx, [doc.knowledge_base_id])
    return DocumentResponse.model_validate(doc)


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdateRequest,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    await get_authorized_kb_ids(session, ctx, [doc.knowledge_base_id])

    if payload.title is not None:
        doc.title = payload.title.strip()
    if payload.tags is not None:
        doc.tags = payload.tags
    if payload.collection_id is not None:
        doc.collection_id = payload.collection_id

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="document.updated",
        resource_type="document",
        resource_id=str(doc.id),
        ip_address=ctx.ip_address,
    )
    await session.flush()
    await session.refresh(doc)
    resp = DocumentResponse.model_validate(doc)
    await session.commit()
    return resp


@router.get("/documents/{document_id}/content")
async def download_or_preview_document(
    document_id: uuid.UUID,
    version_number: int | None = Query(default=None),
    download: bool = Query(default=False),
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    await get_authorized_kb_ids(session, ctx, [doc.knowledge_base_id])

    target_ver_num = version_number or doc.current_version_number
    ver = await session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.organization_id == ctx.organization.id,
            DocumentVersion.document_id == doc.id,
            DocumentVersion.version_number == target_ver_num,
        )
    )
    if ver is None:
        raise NotFoundError("Document version not found")

    raw_bytes = get_object_store().get_bytes(ver.storage_key)
    disposition = "attachment" if download else "inline"
    return Response(
        content=raw_bytes,
        media_type=doc.mime_type,
        headers={
            "Content-Disposition": f'{disposition}; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents/{document_id}/versions", response_model=list[DocumentVersionResponse])
async def list_document_versions(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentVersionResponse]:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    await get_authorized_kb_ids(session, ctx, [doc.knowledge_base_id])

    rows = (
        await session.scalars(
            select(DocumentVersion)
            .where(
                DocumentVersion.organization_id == ctx.organization.id,
                DocumentVersion.document_id == doc.id,
            )
            .order_by(DocumentVersion.version_number.desc())
        )
    ).all()
    return [DocumentVersionResponse.model_validate(v) for v in rows]


@router.get("/documents/{document_id}/chunks", response_model=list[DocumentChunkResponse])
async def inspect_document_chunks(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CHUNK_INSPECT)),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentChunkResponse]:
    ver = await session.scalar(
        select(DocumentVersion)
        .where(
            DocumentVersion.organization_id == ctx.organization.id,
            DocumentVersion.document_id == document_id,
            DocumentVersion.is_active_index.is_(True),
        )
        .order_by(DocumentVersion.version_number.desc())
    )
    if ver is None:
        return []
    chunks = (
        await session.scalars(
            select(DocumentChunk)
            .where(
                DocumentChunk.organization_id == ctx.organization.id,
                DocumentChunk.document_version_id == ver.id,
            )
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(200)
        )
    ).all()
    return [DocumentChunkResponse.model_validate(c) for c in chunks]


@router.post("/documents/{document_id}/reprocess", response_model=IngestionJobResponse)
async def reprocess_document(
    document_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> IngestionJobResponse:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    ver = await session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.organization_id == ctx.organization.id,
            DocumentVersion.document_id == doc.id,
            DocumentVersion.version_number == doc.current_version_number,
        )
    )
    if ver is None:
        raise NotFoundError("Document version not found")

    job = IngestionJob(
        organization_id=ctx.organization.id,
        document_id=doc.id,
        document_version_id=ver.id,
        status=DocumentStatusEnum.QUEUED,
    )
    session.add(job)
    doc.status = DocumentStatusEnum.QUEUED
    ver.status = DocumentStatusEnum.QUEUED
    await session.flush()

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="document.reprocess_requested",
        resource_type="document",
        resource_id=str(doc.id),
        ip_address=ctx.ip_address,
    )
    await session.flush()
    await session.refresh(job)
    job_resp = IngestionJobResponse.model_validate(job)
    await session.commit()

    from ragdi.core.database import set_tenant_context_async

    task_id = _dispatch_ingestion_job(
        background_tasks,
        organization_id=ctx.organization.id,
        document_version_id=ver.id,
        job_id=job.id,
    )
    await set_tenant_context_async(session, ctx.organization.id)
    job.celery_task_id = task_id
    await session.commit()
    return job_resp


@router.delete("/documents/{document_id}")
async def delete_document(
    document_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_DELETE)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    doc = await session.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == ctx.organization.id,
            Document.deleted_at.is_(None),
        )
    )
    if doc is None:
        raise NotFoundError("Document not found")
    await get_authorized_kb_ids(session, ctx, [doc.knowledge_base_id])

    # Soft delete timestamp + immediately deactivate chunks/embeddings so deleted content is excluded from retrieval
    doc.deleted_at = datetime.now(UTC)
    versions = (
        await session.scalars(
            select(DocumentVersion).where(
                DocumentVersion.organization_id == ctx.organization.id,
                DocumentVersion.document_id == doc.id,
            )
        )
    ).all()
    store = get_object_store()
    for ver in versions:
        ver.is_active_index = False
        try:
            store.delete_object(ver.storage_key)
        except Exception as exc:
            logger.warning("storage_delete_failed", storage_key=ver.storage_key, error=str(exc))

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="document.deleted",
        resource_type="document",
        resource_id=str(doc.id),
        ip_address=ctx.ip_address,
    )
    await session.commit()
    return {"status": "deleted"}


@router.get("/ingestion-jobs", response_model=list[IngestionJobResponse])
async def list_ingestion_jobs(
    status: DocumentStatusEnum | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[IngestionJobResponse]:
    stmt = select(IngestionJob).where(IngestionJob.organization_id == ctx.organization.id)
    if status is not None:
        stmt = stmt.where(IngestionJob.status == status)
    rows = (await session.scalars(stmt.order_by(IngestionJob.created_at.desc()).limit(limit))).all()
    return [IngestionJobResponse.model_validate(j) for j in rows]


@router.post("/ingestion-jobs/{job_id}/cancel", response_model=IngestionJobResponse)
async def cancel_ingestion_job(
    job_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_UPDATE)),
    session: AsyncSession = Depends(get_db_session),
) -> IngestionJobResponse:
    job = await session.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.organization_id == ctx.organization.id,
        )
    )
    if job is None:
        raise NotFoundError("Ingestion job not found")
    job.cancellation_requested = True
    if job.status in {DocumentStatusEnum.QUEUED, DocumentStatusEnum.UPLOADED, DocumentStatusEnum.RETRYING}:
        job.status = DocumentStatusEnum.CANCELLED
        job.finished_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(job)
    resp = IngestionJobResponse.model_validate(job)
    await session.commit()
    return resp
