"""Conversational AI assistant, SSE streaming, server-side cancellation, citations, and feedback."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import TenantContext, get_authorized_kb_ids, require_permission
from ragdi.auth.rbac import Permission, has_permission
from ragdi.core.database import get_db_session
from ragdi.core.exceptions import NotFoundError
from ragdi.models.conversation import Citation, Conversation, Feedback, Message
from ragdi.models.governance import ProviderConfig, UsageRecord
from ragdi.models.knowledge import Document, DocumentVersion
from ragdi.observability.metrics import RAG_QUERIES_TOTAL, RAG_RETRIEVAL_DURATION
from ragdi.rag.generation.engine import RAGPipelineResult, run_rag_stream
from ragdi.rag.providers.llm import resolve_llm_provider
from ragdi.schemas.api import (
    ChatQueryRequest,
    CitationResponse,
    ConversationCreate,
    ConversationResponse,
    ConversationUpdate,
    FeedbackCreate,
    MessageResponse,
)
from ragdi.security.tokens import decrypt_secret

router = APIRouter(tags=["conversations"])

# In-memory active stream cancellation registry keyed by conversation_id
_ACTIVE_CANCELLATIONS: dict[uuid.UUID, asyncio.Event] = {}


def _sse_format(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _resolve_org_llm(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    provider_name: str | None,
    model_name: str | None,
) -> Any:
    stmt = select(ProviderConfig).where(
        ProviderConfig.organization_id == organization_id,
        ProviderConfig.provider_type == "llm",
        ProviderConfig.is_enabled.is_(True),
    )
    if provider_name:
        stmt = stmt.where(ProviderConfig.provider_name == provider_name.lower())
    else:
        stmt = stmt.where(ProviderConfig.is_default.is_(True))
    cfg = await session.scalar(stmt)
    if cfg is not None:
        raw_key = decrypt_secret(cfg.encrypted_api_key) if cfg.encrypted_api_key else None
        return resolve_llm_provider(
            provider_name=cfg.provider_name,
            model_name=model_name or cfg.model_name,
            api_key=raw_key,
            base_url=cfg.base_url,
            org_external_approved=cfg.external_processing_approved,
        )
    return resolve_llm_provider(provider_name=provider_name, model_name=model_name)


async def _build_message_response(session: AsyncSession, msg: Message) -> MessageResponse:
    cit_rows = (
        await session.execute(
            select(Citation, Document.title, Document.file_extension, DocumentVersion.version_number)
            .join(Document, Document.id == Citation.document_id)
            .join(DocumentVersion, DocumentVersion.id == Citation.document_version_id)
            .where(Citation.message_id == msg.id)
            .order_by(Citation.citation_index.asc())
        )
    ).all()
    citations = [
        CitationResponse(
            id=c.id,
            document_id=c.document_id,
            document_version_id=c.document_version_id,
            chunk_id=c.chunk_id,
            citation_index=c.citation_index,
            excerpt=c.excerpt,
            page_number=c.page_number,
            section_ref=c.section_ref,
            rerank_score=c.rerank_score,
            is_validated=c.is_validated,
            document_title=doc_title,
            file_extension=file_ext,
            version_number=ver_num,
        )
        for c, doc_title, file_ext, ver_num in cit_rows
    ]
    return MessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        evidence_status=msg.evidence_status,
        model_identifier=msg.model_identifier,
        provider_name=msg.provider_name,
        latency_ms=msg.latency_ms,
        prompt_tokens=msg.prompt_tokens,
        completion_tokens=msg.completion_tokens,
        citations=citations,
        created_at=msg.created_at,
    )


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_conversations(
    q: str | None = Query(default=None),
    include_archived: bool = Query(default=False),
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConversationResponse]:
    stmt = select(Conversation).where(
        Conversation.organization_id == ctx.organization.id,
        Conversation.user_id == ctx.user.id,
    )
    if not include_archived:
        stmt = stmt.where(Conversation.is_archived.is_(False))
    if q:
        stmt = stmt.where(Conversation.title.ilike(f"%{q.strip()}%"))

    rows = (await session.scalars(stmt.order_by(Conversation.updated_at.desc()).limit(100))).all()
    return [ConversationResponse.model_validate(c) for c in rows]


@router.post("/conversations", response_model=ConversationResponse, status_code=201)
async def create_conversation(
    payload: ConversationCreate,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationResponse:
    if payload.knowledge_base_id is not None:
        await get_authorized_kb_ids(session, ctx, [payload.knowledge_base_id])

    conv = Conversation(
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        knowledge_base_id=payload.knowledge_base_id,
        title=(payload.title or "New conversation").strip()[:240],
        selected_document_ids=[str(d) for d in payload.selected_document_ids],
    )
    session.add(conv)
    await session.flush()
    await session.refresh(conv)
    resp = ConversationResponse.model_validate(conv)
    await session.commit()
    return resp


@router.patch("/conversations/{conversation_id}", response_model=ConversationResponse)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationResponse:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")
    if payload.title is not None:
        conv.title = payload.title.strip()[:240]
    if payload.knowledge_base_id is not None:
        await get_authorized_kb_ids(session, ctx, [payload.knowledge_base_id])
        conv.knowledge_base_id = payload.knowledge_base_id
    if payload.selected_document_ids is not None:
        conv.selected_document_ids = [str(d) for d in payload.selected_document_ids]
    if payload.is_archived is not None:
        conv.is_archived = payload.is_archived
    await session.flush()
    await session.refresh(conv)
    resp = ConversationResponse.model_validate(conv)
    await session.commit()
    return resp


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")
    await session.delete(conv)
    await session.commit()
    return {"status": "deleted"}


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
async def list_messages(
    conversation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> list[MessageResponse]:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")

    msgs = (
        await session.scalars(
            select(Message)
            .where(
                Message.organization_id == ctx.organization.id,
                Message.conversation_id == conv.id,
            )
            .order_by(Message.created_at.asc())
        )
    ).all()
    return [await _build_message_response(session, m) for m in msgs]


@router.get("/conversations/{conversation_id}/export")
async def export_conversation(
    conversation_id: uuid.UUID,
    format: str = Query(default="markdown", pattern="^(markdown|json)$"),
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")

    msgs = await list_messages(conversation_id=conversation_id, ctx=ctx, session=session)
    if format == "json":
        payload = {
            "conversation": ConversationResponse.model_validate(conv).model_dump(mode="json"),
            "messages": [m.model_dump(mode="json") for m in msgs],
        }
        return Response(
            content=json.dumps(payload, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="ragdi-{conv.id}.json"'},
        )

    lines = [f"# {conv.title}\n"]
    for m in msgs:
        speaker = "User" if m.role == "user" else "RAGDi Assistant"
        lines.append(f"## {speaker}\n\n{m.content}\n")
        if m.citations:
            lines.append("**Sources:**")
            for c in m.citations:
                loc = f"Page {c.page_number}" if c.page_number else (c.section_ref or "")
                lines.append(f"- [{c.citation_index}] {c.document_title} ({loc})")
            lines.append("")
    return Response(
        content="\n".join(lines),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="ragdi-{conv.id}.md"'},
    )


@router.post("/conversations/{conversation_id}/cancel")
async def cancel_generation(
    conversation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")

    ev = _ACTIVE_CANCELLATIONS.get(conversation_id)
    if ev is not None:
        ev.set()
        return {"cancelled": True}
    return {"cancelled": False}


async def _persist_rag_exchange(
    session: AsyncSession,
    *,
    ctx: TenantContext,
    conv: Conversation,
    question: str,
    idempotency_key: str | None,
    result: RAGPipelineResult,
    kb_id: uuid.UUID | None,
) -> MessageResponse:
    if conv.title == "New conversation":
        conv.title = question.strip()[:80]

    user_msg = Message(
        organization_id=ctx.organization.id,
        conversation_id=conv.id,
        role="user",
        content=question.strip(),
        idempotency_key=idempotency_key,
    )
    session.add(user_msg)
    await session.flush()

    assistant_msg = Message(
        organization_id=ctx.organization.id,
        conversation_id=conv.id,
        role="assistant",
        content=result.answer_text,
        evidence_status=result.validation.evidence_status,
        model_identifier=result.stats.model_name,
        provider_name=result.stats.provider_name,
        latency_ms=result.total_ms,
        prompt_tokens=result.stats.prompt_tokens,
        completion_tokens=result.stats.completion_tokens,
        diagnostics_json=result.diagnostics if has_permission(ctx.role, Permission.SEARCH_DIAGNOSTICS) else {},
    )
    session.add(assistant_msg)
    await session.flush()

    for cit in result.validation.citations:
        session.add(
            Citation(
                organization_id=ctx.organization.id,
                message_id=assistant_msg.id,
                document_id=cit.candidate.document_id,
                document_version_id=cit.candidate.document_version_id,
                chunk_id=cit.candidate.chunk_id,
                citation_index=cit.citation_index,
                excerpt=cit.excerpt,
                page_number=cit.candidate.page_number,
                section_ref=cit.candidate.section_ref,
                rerank_score=cit.candidate.rerank_score,
                is_validated=cit.is_validated,
            )
        )

    session.add(
        UsageRecord(
            organization_id=ctx.organization.id,
            user_id=ctx.user.id,
            knowledge_base_id=kb_id,
            operation="rag_query",
            provider_name=result.stats.provider_name,
            model_name=result.stats.model_name,
            prompt_tokens=result.stats.prompt_tokens,
            completion_tokens=result.stats.completion_tokens,
            retrieval_latency_ms=result.retrieval_ms,
            total_latency_ms=result.total_ms,
            status="success",
            evidence_status=result.validation.evidence_status,
            citation_validation_failed=(not result.validation.is_valid),
        )
    )
    RAG_QUERIES_TOTAL.labels(
        provider=result.stats.provider_name,
        evidence_status=result.validation.evidence_status,
    ).inc()
    RAG_RETRIEVAL_DURATION.observe(result.retrieval_ms / 1000.0)

    await session.flush()
    resp = await _build_message_response(session, assistant_msg)
    await session.commit()
    return resp


@router.post("/conversations/{conversation_id}/messages", response_model=MessageResponse)
async def ask_question_sync(
    conversation_id: uuid.UUID,
    payload: ChatQueryRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> MessageResponse:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")

    if payload.idempotency_key:
        existing_user_msg = await session.scalar(
            select(Message).where(
                Message.conversation_id == conv.id,
                Message.idempotency_key == payload.idempotency_key,
            )
        )
        if existing_user_msg is not None:
            reply = await session.scalar(
                select(Message)
                .where(
                    Message.conversation_id == conv.id,
                    Message.role == "assistant",
                    Message.created_at >= existing_user_msg.created_at,
                )
                .order_by(Message.created_at.asc())
            )
            if reply is not None:
                return await _build_message_response(session, reply)

    target_kb = payload.knowledge_base_id or conv.knowledge_base_id
    allowed_kbs = await get_authorized_kb_ids(session, ctx, [target_kb] if target_kb else None)
    doc_ids = payload.document_ids or (
        [uuid.UUID(d) for d in conv.selected_document_ids] if conv.selected_document_ids else None
    )
    history_rows = (
        await session.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc())
        )
    ).all()
    history = [{"role": m.role, "content": m.content} for m in history_rows]

    llm = await _resolve_org_llm(
        session,
        organization_id=ctx.organization.id,
        provider_name=payload.provider_name,
        model_name=payload.model_name,
    )

    final_result: RAGPipelineResult | None = None
    async for evt in run_rag_stream(
        session,
        organization_id=ctx.organization.id,
        authorized_kb_ids=allowed_kbs,
        question=payload.question,
        llm_provider=llm,
        history=history,
        document_ids=doc_ids,
        retrieval_mode=payload.retrieval_mode,
    ):
        if evt["event"] == "final":
            data_dict: dict[str, Any] = evt["data"]  # type: ignore[assignment]
            final_result = data_dict["result"]

    assert final_result is not None
    return await _persist_rag_exchange(
        session,
        ctx=ctx,
        conv=conv,
        question=payload.question,
        idempotency_key=payload.idempotency_key,
        result=final_result,
        kb_id=target_kb,
    )


@router.post("/conversations/{conversation_id}/messages/stream")
async def ask_question_stream(
    conversation_id: uuid.UUID,
    payload: ChatQueryRequest,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    conv = await session.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == ctx.organization.id,
            Conversation.user_id == ctx.user.id,
        )
    )
    if conv is None:
        raise NotFoundError("Conversation not found")

    target_kb = payload.knowledge_base_id or conv.knowledge_base_id
    allowed_kbs = await get_authorized_kb_ids(session, ctx, [target_kb] if target_kb else None)
    doc_ids = payload.document_ids or (
        [uuid.UUID(d) for d in conv.selected_document_ids] if conv.selected_document_ids else None
    )
    history_rows = (
        await session.scalars(
            select(Message).where(Message.conversation_id == conv.id).order_by(Message.created_at.asc())
        )
    ).all()
    history = [{"role": m.role, "content": m.content} for m in history_rows]
    llm = await _resolve_org_llm(
        session,
        organization_id=ctx.organization.id,
        provider_name=payload.provider_name,
        model_name=payload.model_name,
    )

    cancel_event = asyncio.Event()
    _ACTIVE_CANCELLATIONS[conversation_id] = cancel_event

    async def event_generator() -> AsyncIterator[str]:
        try:
            async for evt in run_rag_stream(
                session,
                organization_id=ctx.organization.id,
                authorized_kb_ids=allowed_kbs,
                question=payload.question,
                llm_provider=llm,
                history=history,
                document_ids=doc_ids,
                retrieval_mode=payload.retrieval_mode,
            ):
                if cancel_event.is_set():
                    yield _sse_format("cancelled", {"conversation_id": str(conversation_id)})
                    return
                if evt["event"] == "retrieval":
                    yield _sse_format("retrieval", evt["data"])  # type: ignore[arg-type]
                elif evt["event"] == "token":
                    yield _sse_format("token", evt["data"])  # type: ignore[arg-type]
                elif evt["event"] == "final":
                    result: RAGPipelineResult = evt["data"]["result"]  # type: ignore[index]
                    msg_resp = await _persist_rag_exchange(
                        session,
                        ctx=ctx,
                        conv=conv,
                        question=payload.question,
                        idempotency_key=payload.idempotency_key,
                        result=result,
                        kb_id=target_kb,
                    )
                    yield _sse_format("final", msg_resp.model_dump(mode="json"))
        except Exception as exc:
            yield _sse_format("error", {"message": str(exc)})
        finally:
            _ACTIVE_CANCELLATIONS.pop(conversation_id, None)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/citations/{citation_id}", response_model=CitationResponse)
async def get_citation_detail(
    citation_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.DOC_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> CitationResponse:
    row = (
        await session.execute(
            select(Citation, Document.title, Document.file_extension, DocumentVersion.version_number)
            .join(Document, Document.id == Citation.document_id)
            .join(DocumentVersion, DocumentVersion.id == Citation.document_version_id)
            .where(
                Citation.id == citation_id,
                Citation.organization_id == ctx.organization.id,
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("Citation not found")
    c, doc_title, file_ext, ver_num = row[0], row[1], row[2], row[3]
    return CitationResponse(
        id=c.id,
        document_id=c.document_id,
        document_version_id=c.document_version_id,
        chunk_id=c.chunk_id,
        citation_index=c.citation_index,
        excerpt=c.excerpt,
        page_number=c.page_number,
        section_ref=c.section_ref,
        rerank_score=c.rerank_score,
        is_validated=c.is_validated,
        document_title=doc_title,
        file_extension=file_ext,
        version_number=ver_num,
    )


@router.post("/feedback", status_code=201)
async def submit_feedback(
    payload: FeedbackCreate,
    ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    msg = await session.scalar(
        select(Message).where(
            Message.id == payload.message_id,
            Message.organization_id == ctx.organization.id,
        )
    )
    if msg is None:
        raise NotFoundError("Message not found")

    existing = await session.scalar(
        select(Feedback).where(
            Feedback.message_id == msg.id,
            Feedback.user_id == ctx.user.id,
            Feedback.organization_id == ctx.organization.id,
        )
    )
    if existing is None:
        session.add(
            Feedback(
                organization_id=ctx.organization.id,
                message_id=msg.id,
                user_id=ctx.user.id,
                rating=payload.rating,
                comment=payload.comment,
            )
        )
    else:
        existing.rating = payload.rating
        existing.comment = payload.comment
    await session.commit()
    return {"status": "recorded"}
