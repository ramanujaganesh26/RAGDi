"""End-to-end synchronous/worker document ingestion pipeline with atomic index cutover."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ragdi.core.config import get_settings
from ragdi.core.database import set_tenant_context_sync
from ragdi.ingestion.chunking.engine import chunk_extracted_document
from ragdi.ingestion.extractors.parsers import extract_document_bytes
from ragdi.models.knowledge import (
    ChunkEmbedding,
    Document,
    DocumentChunk,
    DocumentStatusEnum,
    DocumentVersion,
    IngestionJob,
)
from ragdi.observability.logging import get_logger
from ragdi.rag.embeddings.providers import get_embedding_service
from ragdi.storage.object_store import get_object_store

logger = get_logger(__name__)


def _check_cancelled(session: Session, job: IngestionJob) -> bool:
    session.refresh(job)
    return bool(job.cancellation_requested)


def _update_status(
    session: Session,
    *,
    doc: Document,
    version: DocumentVersion,
    job: IngestionJob,
    status: DocumentStatusEnum,
    progress: int,
    error_message: str | None = None,
) -> None:
    doc.status = status
    version.status = status
    job.status = status
    job.progress_percent = progress
    if error_message is not None:
        version.error_message = error_message
        job.error_message = error_message
    session.commit()


def process_document_version(
    session: Session,
    *,
    organization_id: uuid.UUID,
    document_version_id: uuid.UUID,
    job_id: uuid.UUID,
) -> dict[str, object]:
    """Run extraction, chunking, embedding, and atomic index activation for one DocumentVersion."""
    set_tenant_context_sync(session, organization_id)
    settings = get_settings()

    version = session.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == document_version_id,
            DocumentVersion.organization_id == organization_id,
        )
    )
    job = session.scalar(
        select(IngestionJob).where(
            IngestionJob.id == job_id,
            IngestionJob.organization_id == organization_id,
        )
    )
    if version is None or job is None:
        raise ValueError("DocumentVersion or IngestionJob not found")

    doc = session.scalar(
        select(Document).where(
            Document.id == version.document_id,
            Document.organization_id == organization_id,
        )
    )
    if doc is None or doc.deleted_at is not None:
        job.status = DocumentStatusEnum.CANCELLED
        job.finished_at = datetime.now(UTC)
        session.commit()
        return {"status": "cancelled", "reason": "document_deleted"}

    job.started_at = datetime.now(UTC)
    job.attempts = (job.attempts or 0) + 1

    try:
        if _check_cancelled(session, job):
            _update_status(
                session,
                doc=doc,
                version=version,
                job=job,
                status=DocumentStatusEnum.CANCELLED,
                progress=0,
            )
            return {"status": "cancelled"}

        _update_status(
            session,
            doc=doc,
            version=version,
            job=job,
            status=DocumentStatusEnum.EXTRACTING,
            progress=20,
        )

        store = get_object_store()
        raw_bytes = store.get_bytes(version.storage_key)
        extracted = extract_document_bytes(
            data=raw_bytes,
            extension=doc.file_extension,
            filename=doc.filename,
            prefer_docling=True,
        )
        version.parser_name = extracted.parser_name
        version.page_count = extracted.page_count
        version.extracted_metadata_json = extracted.extracted_metadata

        if _check_cancelled(session, job):
            _update_status(
                session,
                doc=doc,
                version=version,
                job=job,
                status=DocumentStatusEnum.CANCELLED,
                progress=25,
            )
            return {"status": "cancelled"}

        _update_status(
            session,
            doc=doc,
            version=version,
            job=job,
            status=DocumentStatusEnum.CHUNKING,
            progress=45,
        )
        generated_chunks = chunk_extracted_document(
            extracted,
            strategy=settings.chunk_strategy,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
        if not generated_chunks:
            raise ValueError("Document extraction produced zero searchable text chunks")

        version.chunk_strategy_version = generated_chunks[0].chunking_strategy_version
        version.chunk_count = len(generated_chunks)

        _update_status(
            session,
            doc=doc,
            version=version,
            job=job,
            status=DocumentStatusEnum.EMBEDDING,
            progress=70,
        )

        embed_service = get_embedding_service()
        embeddable = [c for c in generated_chunks if not c.is_parent_only]
        vectors = embed_service.embed_texts([c.content for c in embeddable])

        if _check_cancelled(session, job):
            _update_status(
                session,
                doc=doc,
                version=version,
                job=job,
                status=DocumentStatusEnum.CANCELLED,
                progress=75,
            )
            return {"status": "cancelled"}

        _update_status(
            session,
            doc=doc,
            version=version,
            job=job,
            status=DocumentStatusEnum.INDEXING,
            progress=90,
        )

        # Persist chunks first (parents before children)
        parent_chunks = [c for c in generated_chunks if c.is_parent_only]
        child_or_normal = [c for c in generated_chunks if not c.is_parent_only]
        for group in (parent_chunks, child_or_normal):
            for c in group:
                session.add(
                    DocumentChunk(
                        id=c.chunk_id,
                        organization_id=organization_id,
                        knowledge_base_id=doc.knowledge_base_id,
                        document_id=doc.id,
                        document_version_id=version.id,
                        parent_chunk_id=c.parent_chunk_id,
                        chunk_index=c.chunk_index,
                        content=c.content,
                        content_hash=c.content_hash,
                        token_count=c.token_count,
                        page_number=c.page_number,
                        section_ref=c.section_ref,
                        heading_hierarchy=c.heading_hierarchy,
                        source_location_json=c.source_location_json,
                        chunking_strategy_version=c.chunking_strategy_version,
                        is_parent_only=c.is_parent_only,
                    )
                )
            session.flush()

        for chunk_obj, vec in zip(embeddable, vectors, strict=True):
            session.add(
                ChunkEmbedding(
                    organization_id=organization_id,
                    knowledge_base_id=doc.knowledge_base_id,
                    document_id=doc.id,
                    document_version_id=version.id,
                    chunk_id=chunk_obj.chunk_id,
                    embedding_model=embed_service.model_name,
                    dimensions=embed_service.dimensions,
                    embedding=vec,
                    is_active=True,
                )
            )

        # Atomic cutover: deactivate older version embeddings only after new index succeeds
        session.execute(
            update(ChunkEmbedding)
            .where(
                ChunkEmbedding.organization_id == organization_id,
                ChunkEmbedding.document_id == doc.id,
                ChunkEmbedding.document_version_id != version.id,
            )
            .values(is_active=False)
        )
        session.execute(
            update(DocumentVersion)
            .where(
                DocumentVersion.organization_id == organization_id,
                DocumentVersion.document_id == doc.id,
                DocumentVersion.id != version.id,
            )
            .values(is_active_index=False)
        )

        version.is_active_index = True
        version.status = DocumentStatusEnum.READY
        doc.status = DocumentStatusEnum.READY
        doc.current_version_number = version.version_number
        job.status = DocumentStatusEnum.READY
        job.progress_percent = 100
        job.finished_at = datetime.now(UTC)
        job.error_message = None
        session.commit()

        logger.info(
            "document_ingestion_completed",
            document_id=str(doc.id),
            version_id=str(version.id),
            chunks=len(generated_chunks),
            parser=extracted.parser_name,
        )
        return {
            "status": "ready",
            "chunk_count": len(generated_chunks),
            "parser": extracted.parser_name,
        }
    except Exception as exc:
        session.rollback()
        set_tenant_context_sync(session, organization_id)
        doc_reload = session.scalar(select(Document).where(Document.id == version.document_id))
        ver_reload = session.scalar(select(DocumentVersion).where(DocumentVersion.id == document_version_id))
        job_reload = session.scalar(select(IngestionJob).where(IngestionJob.id == job_id))
        if doc_reload and ver_reload and job_reload:
            err_msg = str(exc)[:1000]
            ver_reload.status = DocumentStatusEnum.FAILED
            ver_reload.error_message = err_msg
            # Preserve ready status on doc if an earlier active version exists!
            has_prior_active = session.scalar(
                select(DocumentVersion.id).where(
                    DocumentVersion.document_id == doc_reload.id,
                    DocumentVersion.is_active_index.is_(True),
                )
            )
            if not has_prior_active:
                doc_reload.status = DocumentStatusEnum.FAILED
            job_reload.status = DocumentStatusEnum.FAILED
            job_reload.error_message = err_msg
            job_reload.finished_at = datetime.now(UTC)
            session.commit()
        logger.error("document_ingestion_failed", version_id=str(document_version_id), error=str(exc))
        raise
