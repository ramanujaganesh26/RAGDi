"""Tests for auth_service token rotation/reuse detection, LLM providers, RAG streaming, and API routes."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from ragdi.auth.dependencies import (
    AuthenticatedPrincipal,
    TenantContext,
    get_current_principal,
    get_db_session,
    get_tenant_context,
)
from ragdi.core.exceptions import AuthenticationError, ConflictError, ValidationError
from ragdi.main import app
from ragdi.models.auth import (
    AuthActionToken,
    Membership,
    Organization,
    RoleEnum,
    User,
    UserSession,
)
from ragdi.models.conversation import Conversation
from ragdi.models.governance import AuditLog
from ragdi.models.knowledge import KnowledgeBase
from ragdi.rag.generation.engine import run_rag_stream
from ragdi.rag.providers.llm import (
    DeterministicTestLLMProvider,
    OllamaLLMProvider,
    resolve_llm_provider,
)
from ragdi.rag.retrieval.retriever import RetrievalResult, RetrievedCandidate
from ragdi.security.passwords import hash_password
from ragdi.services.auth_service import (
    authenticate_user,
    register_user,
    request_password_reset,
    reset_password_with_token,
    revoke_all_user_sessions,
    revoke_session,
    rotate_refresh_token,
    verify_email_token,
)
from ragdi.storage.object_store import reset_object_store


class _InMemoryAsyncSession:
    """Minimal stateful async session stub for exercising auth_service business logic."""

    def __init__(self) -> None:
        self.users: list[User] = []
        self.orgs: list[Organization] = []
        self.memberships: list[Membership] = []
        self.sessions: list[UserSession] = []
        self.action_tokens: list[AuthActionToken] = []
        self.kbs: list[KnowledgeBase] = []
        self.audits: list[AuditLog] = []

    def add(self, obj: Any) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        now = datetime.now(UTC)
        if getattr(obj, "created_at", None) is None:
            obj.created_at = now
        if getattr(obj, "updated_at", None) is None:
            obj.updated_at = now

        if isinstance(obj, User):
            self.users.append(obj)
        elif isinstance(obj, Organization):
            if obj.retention_days is None:
                obj.retention_days = 365
            self.orgs.append(obj)
        elif isinstance(obj, Membership):
            if obj.role is None:
                obj.role = RoleEnum.MEMBER
            obj.is_active = True
            self.memberships.append(obj)
        elif isinstance(obj, UserSession):
            self.sessions.append(obj)
        elif isinstance(obj, AuthActionToken):
            self.action_tokens.append(obj)
        elif isinstance(obj, KnowledgeBase):
            self.kbs.append(obj)
        elif isinstance(obj, AuditLog):
            self.audits.append(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def scalar(self, stmt: Any) -> Any:
        txt = str(stmt)
        params = stmt.compile().params
        if "FROM users" in txt:
            email = next((v for k, v in params.items() if "email" in k), None)
            uid = next((v for k, v in params.items() if "id" in k), None)
            for u in self.users:
                if email and u.email == email:
                    return u
                if uid and u.id == uid:
                    return u
            return None
        if "FROM sessions" in txt:
            rhash = next((v for k, v in params.items() if "refresh_token_hash" in k), None)
            for s in self.sessions:
                if rhash and s.refresh_token_hash == rhash:
                    return s
            return None
        if "FROM auth_action_tokens" in txt:
            thash = next((v for k, v in params.items() if "token_hash" in k), None)
            purpose = next((v for k, v in params.items() if "purpose" in k), None)
            for t in self.action_tokens:
                if t.token_hash == thash and (not purpose or t.purpose == purpose):
                    return t
            return None
        return None

    async def execute(self, stmt: Any, bind_params: dict[str, Any] | None = None) -> Any:
        _ = bind_params
        txt = str(stmt)
        params = stmt.compile().params
        if txt.lstrip().upper().startswith("UPDATE SESSIONS"):
            fam = next((v for k, v in params.items() if "family_id" in k), None)
            uid = next((v for k, v in params.items() if "user_id" in k), None)
            rhash = next((v for k, v in params.items() if "refresh_token_hash" in k), None)
            reason = next((v for k, v in params.items() if "revoke_reason" in k), "revoked")
            now = datetime.now(UTC)
            for s in self.sessions:
                if s.revoked_at is not None:
                    continue
                matches_fam = bool(fam and s.family_id == fam)
                matches_uid = bool(uid and s.user_id == uid)
                matches_hash = bool(rhash and s.refresh_token_hash == rhash)
                if matches_fam or matches_uid or matches_hash:
                    s.revoked_at = now
                    s.revoke_reason = reason

        class _Res:
            def __init__(self, rows: list[Any]) -> None:
                self._rows = rows

            def all(self) -> list[Any]:
                return self._rows

        if "FROM organizations" in txt:
            rows = []
            for m in self.memberships:
                org = next((o for o in self.orgs if o.id == m.organization_id), None)
                if org:
                    rows.append((org, m.role))
            return _Res(rows)
        return _Res([])


@pytest.mark.asyncio
async def test_auth_service_full_lifecycle_and_reuse_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    from ragdi.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    sess = _InMemoryAsyncSession()

    issued, verify_tok = await register_user(
        sess,  # type: ignore[arg-type]
        email="alice@example.com",
        full_name="Alice Engineer",
        password="VeryStrongPassword!2026",
        organization_name="Alice Corp",
    )
    assert issued.user.email == "alice@example.com"
    assert len(issued.organizations) == 1
    assert issued.organizations[0].role == RoleEnum.OWNER

    with pytest.raises(ConflictError):
        await register_user(
            sess,  # type: ignore[arg-type]
            email="alice@example.com",
            full_name="Alice Dup",
            password="VeryStrongPassword!2026",
        )

    verified = await verify_email_token(sess, raw_token=verify_tok)  # type: ignore[arg-type]
    assert verified.is_email_verified is True
    with pytest.raises(ValidationError):
        await verify_email_token(sess, raw_token=verify_tok)  # type: ignore[arg-type]

    authed = await authenticate_user(
        sess,  # type: ignore[arg-type]
        email="alice@example.com",
        password="VeryStrongPassword!2026",
    )
    assert authed.access_token

    with pytest.raises(AuthenticationError):
        await authenticate_user(sess, email="alice@example.com", password="WrongPassword")  # type: ignore[arg-type]

    # Rotate refresh token cleanly
    rotated = await rotate_refresh_token(sess, raw_refresh_token=authed.refresh_token)  # type: ignore[arg-type]
    assert rotated.refresh_token != authed.refresh_token

    # Replay the ALREADY rotated refresh token -> must detect reuse and revoke entire token family!
    with pytest.raises(AuthenticationError, match="reuse detected"):
        await rotate_refresh_token(sess, raw_refresh_token=authed.refresh_token)  # type: ignore[arg-type]

    # Subsequent attempt with the newer token in the same compromised family must also fail!
    with pytest.raises(AuthenticationError):
        await rotate_refresh_token(sess, raw_refresh_token=rotated.refresh_token)  # type: ignore[arg-type]

    # Password recovery & reset
    reset_tok = await request_password_reset(sess, email="alice@example.com")  # type: ignore[arg-type]
    assert reset_tok is not None
    await reset_password_with_token(
        sess, raw_token=reset_tok, new_password="BrandNewPassword!2026"  # type: ignore[arg-type]
    )
    re_authed = await authenticate_user(
        sess, email="alice@example.com", password="BrandNewPassword!2026"  # type: ignore[arg-type]
    )
    await revoke_session(sess, raw_refresh_token=re_authed.refresh_token, session_id=None)  # type: ignore[arg-type]
    await revoke_all_user_sessions(sess, user_id=issued.user.id)  # type: ignore[arg-type]
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_rag_stream_with_mocked_retrieval(monkeypatch: pytest.MonkeyPatch) -> None:
    cand = RetrievedCandidate(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        document_title="Acme_Policy.md",
        file_extension="md",
        version_number=1,
        content="Full-time employees accrue 22 days of paid annual leave per calendar year.",
        page_number=1,
        section_ref="Leave",
        rrf_score=0.032,
    )

    async def _fake_retrieve(*_args: Any, **_kwargs: Any) -> RetrievalResult:
        return RetrievalResult(
            candidates=[cand],
            vector_hits=[{"chunk_id": str(cand.chunk_id)}],
            keyword_hits=[{"chunk_id": str(cand.chunk_id)}],
            fused_hits=[{"chunk_id": str(cand.chunk_id)}],
            retrieval_ms=5,
        )

    monkeypatch.setattr("ragdi.rag.generation.engine.retrieve_candidates", _fake_retrieve)

    class _DummySession:
        pass

    events: list[dict[str, Any]] = []
    async for evt in run_rag_stream(
        _DummySession(),  # type: ignore[arg-type]
        organization_id=uuid.uuid4(),
        authorized_kb_ids=[cand.knowledge_base_id],
        question="How many days of annual leave do employees accrue?",
        llm_provider=DeterministicTestLLMProvider(),
        use_reranker=False,
    ):
        events.append(evt)

    assert any(e["event"] == "retrieval" for e in events)
    assert any(e["event"] == "token" for e in events)
    final_evt = next(e for e in events if e["event"] == "final")
    result = final_evt["data"]["result"]
    assert result.validation.evidence_status == "grounded"
    assert "22 days" in result.answer_text


@pytest.mark.asyncio
async def test_ollama_provider_streaming_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    ndjson = (
        b'{"message":{"content":"Acme "},"done":false}\n'
        b'{"message":{"content":"Policy [1]."},"done":true,"prompt_eval_count":12,"eval_count":4}\n'
    )

    class _MockTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/api/tags"):
                return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})
            return httpx.Response(200, content=ndjson)

    orig_async_client = httpx.AsyncClient

    def _patched_client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        kwargs["transport"] = _MockTransport()
        return orig_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", _patched_client)
    provider = OllamaLLMProvider("http://localhost:11434", "qwen2.5:7b")
    assert await provider.health_check() is True
    models = await provider.list_models()
    assert models == [
        {"name": "qwen2.5:7b", "size_bytes": 0, "parameter_size": "", "quantization": ""}
    ]
    out: list[str] = []
    async for tok in provider.stream_chat(messages=[{"role": "user", "content": "hi"}]):
        out.append(tok)
    assert "".join(out) == "Acme Policy [1]."
    assert resolve_llm_provider(provider_name="deterministic").provider_name == "deterministic"


def test_admin_endpoints_and_system_status_with_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    from ragdi.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    get_settings.cache_clear()
    reset_object_store()

    user = User(
        id=uuid.uuid4(),
        email="owner@example.com",
        full_name="Owner",
        password_hash=hash_password("Pass!123456"),
        is_active=True,
        is_email_verified=True,
        created_at=datetime.now(UTC),
    )
    org = Organization(
        id=uuid.uuid4(),
        name="Acme",
        slug="acme",
        retention_days=365,
        created_at=datetime.now(UTC),
    )
    membership = Membership(
        id=uuid.uuid4(),
        user_id=user.id,
        organization_id=org.id,
        role=RoleEnum.OWNER,
        created_at=datetime.now(UTC),
    )
    ctx = TenantContext(
        user=user,
        organization=org,
        membership=membership,
        role=RoleEnum.OWNER,
        session_id=uuid.uuid4(),
        ip_address="127.0.0.1",
    )
    kb = KnowledgeBase(
        id=uuid.uuid4(),
        organization_id=org.id,
        name="General",
        is_default=True,
        is_restricted=False,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    conv = Conversation(
        id=uuid.uuid4(),
        organization_id=org.id,
        user_id=user.id,
        title="Test Conv",
        selected_document_ids=[],
        is_archived=False,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )

    class _FakeAdminSession:
        def add(self, obj: Any) -> None:
            if getattr(obj, "id", None) is None:
                obj.id = uuid.uuid4()
            now = datetime.now(UTC)
            if getattr(obj, "created_at", None) is None:
                obj.created_at = now
            if getattr(obj, "updated_at", None) is None:
                obj.updated_at = now

        async def flush(self) -> None:
            return None

        async def commit(self) -> None:
            return None

        async def refresh(self, _o: Any) -> None:
            return None

        async def scalar(self, stmt: Any) -> Any:
            txt = str(stmt)
            if "count(" in txt.lower():
                return 1
            if "FROM conversations" in txt:
                return conv
            if "FROM knowledge_bases" in txt and "WHERE knowledge_bases.name" not in txt:
                return kb
            return None

        async def scalars(self, stmt: Any) -> Any:
            txt = str(stmt)

            class _R:
                def __init__(self, items: list[Any]) -> None:
                    self._items = items

                def all(self) -> list[Any]:
                    return self._items

            if "FROM knowledge_bases" in txt:
                return _R([kb])
            if "FROM conversations" in txt:
                return _R([conv])
            return _R([])

        async def execute(self, stmt: Any) -> Any:
            txt = str(stmt)

            class _R:
                def __init__(self, rows: list[Any], one_val: Any = None) -> None:
                    self._rows = rows
                    self._one = one_val

                def all(self) -> list[Any]:
                    return self._rows

                def one(self) -> Any:
                    return self._one

            if "FROM usage_records" in txt and "date_trunc" not in txt and "GROUP BY" not in txt:
                return _R([], (0, 0, 0, 0, 0, 0.0, 0))
            return _R([])

    app.dependency_overrides[get_tenant_context] = lambda: ctx
    app.dependency_overrides[get_current_principal] = lambda: AuthenticatedPrincipal(
        user=user, session_id=ctx.session_id
    )
    app.dependency_overrides[get_db_session] = lambda: _FakeAdminSession()

    try:
        client = TestClient(app)
        assert client.get("/api/v1/knowledge-bases").status_code == 200
        assert client.get("/api/v1/conversations").status_code == 200
        assert client.get("/api/v1/analytics/summary").status_code == 200
        assert client.get("/api/v1/analytics/export?format=json").status_code == 200
        assert client.get("/api/v1/audit-logs").status_code == 200
        assert client.get("/api/v1/evaluations/datasets").status_code == 200
        assert client.get("/api/v1/evaluations/runs").status_code == 200
        assert client.get("/api/v1/providers").status_code == 200
        ollama_resp = client.get("/api/v1/providers/ollama/models")
        assert ollama_resp.status_code == 200
        assert "models" in ollama_resp.json()
        assert client.get("/api/v1/ingestion-jobs").status_code == 200
        assert client.get("/api/v1/health/status").status_code == 200
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
