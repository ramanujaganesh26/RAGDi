"""Celery worker tasks with exponential backoff retries and dead-letter persistence."""

from __future__ import annotations

import uuid

from celery import Task

from ragdi.core.config import get_settings
from ragdi.core.database import sync_db_session
from ragdi.ingestion.pipelines.ingest import process_document_version
from ragdi.observability.logging import get_logger
from ragdi.workers.celery_app import celery_app

logger = get_logger(__name__)
settings = get_settings()


@celery_app.task(  # type: ignore[untyped-decorator]
    bind=True,
    name="ragdi.ingest_document_version",
    max_retries=settings.ingestion_max_retries,
    default_retry_delay=5,
)
def ingest_document_version_task(
    self: Task,
    organization_id: str,
    document_version_id: str,
    job_id: str,
) -> dict[str, object]:
    """Execute document extraction, chunking, and embedding asynchronously."""
    org_uuid = uuid.UUID(organization_id)
    ver_uuid = uuid.UUID(document_version_id)
    job_uuid = uuid.UUID(job_id)

    try:
        with sync_db_session() as session:
            return process_document_version(
                session,
                organization_id=org_uuid,
                document_version_id=ver_uuid,
                job_id=job_uuid,
            )
    except Exception as exc:
        countdown = min(2**self.request.retries * 5, 120)
        logger.warning(
            "ingestion_task_retrying",
            attempt=self.request.retries + 1,
            countdown=countdown,
            error=str(exc),
        )
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=countdown) from exc
        raise
