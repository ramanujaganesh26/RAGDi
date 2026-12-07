"""Comprehensive unit & contract tests for logging, email, storage, auth, ingestion, and API RBAC."""
from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ragdi.auth.dependencies import (
    AuthenticatedPrincipal,
    TenantContext,
    get_current_principal,
    get_db_session,
    get_tenant_context,
)
from ragdi.core.exceptions import NotFoundError
from ragdi.ingestion.pipelines.ingest import process_document_version
from ragdi.main import app
from ragdi.models.auth import Membership, Organization, RoleEnum, User
from ragdi.models.knowledge import Document, DocumentStatusEnum, DocumentVersion, IngestionJob
from ragdi.observability.logging import (
    configure_logging,
    correlation_id_var,
    org_id_var,
    redact_sensitive_processor,
)
from ragdi.rag.embeddings.providers import reset_embedding_service
from ragdi.services.email_service import EmailService
from ragdi.storage.object_store import LocalObjectStore, get_object_store, reset_object_store


def test_logging_redaction_and_correlation_ids() -> None:
    configure_logging("INFO", "json")
    t1 = correlation_id_var.set("req-123")
    t2 = org_id_var.set("org-456")
    try:
        out = redact_sensitive_processor(
            None,
            "info",
            {
                "event": "login_attempt",
                "password": "super-secret-password",
                "api_key": "sk-secret",
                "header": "Bearer secret-jwt-token-xyz",
                "nested": {"refresh_token": "abc"},
            },
        )
        assert out["correlation_id"] == "req-123"
        assert out["organization_id"] == "org-456"
        assert out["password"] == "[REDACTED]"
        assert out["api_key"] == "[REDACTED]"
        assert out["header"] == "Bearer [REDACTED]"
        assert out["nested"]["refresh_token"] == "[REDACTED]"
    finally:
        correlation_id_var.reset(t1)
        org_id_var.reset(t2)


def test_email_service_captures_in_test_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    from ragdi.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    svc = EmailService()
    svc.send_email(recipient="test@acme.invalid", subject="Verify", body_text="Token body")
    assert len(svc.outbox) == 1
    assert svc.outbox[0].recipient == "test@acme.invalid"
    get_settings.cache_clear()


def test_local_object_store_delete_and_health(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path)
    assert store.health_check() is True
    store.put_bytes("orgs/1/doc.txt", b"data", "text/plain")
    store.delete_object("orgs/1/doc.txt")
    with pytest.raises(NotFoundError):
        store.get_bytes("orgs/1/doc.txt")


def test_ingestion_pipeline_executes_and_handles_cancellation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ragdi.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_PATH", str(tmp_path))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "deterministic")
    get_settings.cache_clear()
    reset_object_store()
    reset_embedding_service()

    org_id = uuid.uuid4()
    kb_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    ver_id = uuid.uuid4()
    job_id = uuid.uuid4()
    key = f"orgs/{org_id}/docs/{doc_id}/v1/sample.md"
    get_object_store().put_bytes(
        key,
        b"# Acme Policy\n\n## Annual Leave\n\nFull-time staff receive 22 paid days.",
        "text/markdown",
    )

    doc = Document(
        id=doc_id,
        organization_id=org_id,
        knowledge_base_id=kb_id,
        title="Policy.md",
        filename="Policy.md",
        mime_type="text/markdown",
        file_extension="md",
        file_size_bytes=64,
        content_sha256="abc",
        status=DocumentStatusEnum.QUEUED,
        current_version_number=1,
    )
    ver = DocumentVersion(
        id=ver_id,
        organization_id=org_id,
        document_id=doc_id,
        version_number=1,
        storage_key=key,
        content_sha256="abc",
        file_size_bytes=64,
        status=DocumentStatusEnum.QUEUED,
    )
    job = IngestionJob(
        id=job_id,
        organization_id=org_id,
        document_id=doc_id,
        document_version_id=ver_id,
        status=DocumentStatusEnum.QUEUED,
        cancellation_requested=False,
    )

    class _FakeSyncSession:
        def __init__(self) -> None:
            self.added: list[Any] = []
            self.committed = 0

        def execute(self, *_args: Any, **_kwargs: Any) -> Any:
            return None

        def scalar(self, stmt: Any) -> Any:
            txt = str(stmt)
            if "FROM document_versions" in txt:
                return ver
            if "FROM ingestion_jobs" in txt:
                return job
            if "FROM documents" in txt:
                return doc
            return None

        def refresh(self, _obj: Any) -> None:
            return None

        def add(self, obj: Any) -> None:
            self.added.append(obj)

        def flush(self) -> None:
            return None

        def commit(self) -> None:
            self.committed += 1

        def rollback(self) -> None:
            return None

    fake_sess = _FakeSyncSession()
    res = process_document_version(
        fake_sess,  # type: ignore[arg-type]
        organization_id=org_id,
        document_version_id=ver_id,
        job_id=job_id,
    )
    assert res["status"] == "ready"
    assert doc.status == DocumentStatusEnum.READY
    assert ver.is_active_index is True
    assert job.progress_percent == 100
    assert len(fake_sess.added) >= 2

    # Cancellation branch
    job_cancel = IngestionJob(
        id=uuid.uuid4(),
        organization_id=org_id,
        document_id=doc_id,
        document_version_id=ver_id,
        status=DocumentStatusEnum.QUEUED,
        cancellation_requested=True,
    )
    fake_sess_cancel = _FakeSyncSession()
    fake_sess_cancel.scalar = lambda stmt: (  # type: ignore[method-assign]
        ver if "FROM document_versions" in str(stmt)
        else job_cancel if "FROM ingestion_jobs" in str(stmt)
        else doc
    )
    cancel_res = process_document_version(
        fake_sess_cancel,  # type: ignore[arg-type]
        organization_id=org_id,
        document_version_id=ver_id,
        job_id=job_cancel.id,
    )
    assert cancel_res["status"] == "cancelled"
    get_settings.cache_clear()


def test_rbac_blocks_viewer_upload_and_member_audit_logs() -> None:
    user = User(
        id=uuid.uuid4(),
        email="viewer@example.com",
        full_name="Viewer",
        password_hash="h",
        is_active=True,
        is_email_verified=True,
        created_at=datetime.now(UTC),
    )
    org = Organization(id=uuid.uuid4(), name="Acme", slug="acme")
    membership = Membership(id=uuid.uuid4(), user_id=user.id, organization_id=org.id, role=RoleEnum.VIEWER)
    ctx = TenantContext(
        user=user,
        organization=org,
        membership=membership,
        role=RoleEnum.VIEWER,
        session_id=uuid.uuid4(),
        ip_address="127.0.0.1",
    )

    class _FakeAsyncSession:
        async def scalar(self, *_a: Any, **_kw: Any) -> Any:
            return None

        async def scalars(self, *_a: Any, **_kw: Any) -> Any:
            class _R:
                def all(self) -> list[Any]:
                    return []

            return _R()

        async def execute(self, *_a: Any, **_kw: Any) -> Any:
            class _R:
                def all(self) -> list[Any]:
                    return []

                def first(self) -> Any:
                    return None

            return _R()

        async def commit(self) -> None:
            return None

    app.dependency_overrides[get_tenant_context] = lambda: ctx
    app.dependency_overrides[get_current_principal] = lambda: AuthenticatedPrincipal(
        user=user, session_id=ctx.session_id
    )
    app.dependency_overrides[get_db_session] = lambda: _FakeAsyncSession()

    try:
        client = TestClient(app)
        resp_audit = client.get("/api/v1/audit-logs")
        assert resp_audit.status_code == 403

        resp_kb_create = client.post("/api/v1/knowledge-bases", json={"name": "Restricted"})
        assert resp_kb_create.status_code == 403

        resp_upload = client.post(
            "/api/v1/documents/upload",
            data={"knowledge_base_id": str(uuid.uuid4())},
            files={"files": ("test.txt", io.BytesIO(b"hello"), "text/plain")},
        )
        assert resp_upload.status_code == 403

        resp_profile = client.get("/api/v1/users/me")
        assert resp_profile.status_code == 200
        assert resp_profile.json()["user"]["email"] == "viewer@example.com"
    finally:
        app.dependency_overrides.clear()
