"""Intelligent enterprise document search and administrator retrieval diagnostics."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import TenantContext, get_authorized_kb_ids, require_permission
from ragdi.auth.rbac import Permission, has_permission
from ragdi.core.database import get_db_session
from ragdi.rag.reranking.reranker import get_reranker
from ragdi.rag.retrieval.retriever import retrieve_candidates
from ragdi.schemas.api import SearchHitResponse, SearchRequest, SearchResponse

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search_documents(
    payload: SearchRequest,
    ctx: TenantContext = Depends(require_permission(Permission.SEARCH_QUERY)),
    session: AsyncSession = Depends(get_db_session),
) -> SearchResponse:
    allowed_kbs = await get_authorized_kb_ids(session, ctx, payload.knowledge_base_ids)
    if not allowed_kbs:
        return SearchResponse(
            query=payload.query,
            mode=payload.mode,
            total_hits=0,
            retrieval_ms=0,
            hits=[],
        )

    res = await retrieve_candidates(
        session,
        organization_id=ctx.organization.id,
        authorized_kb_ids=allowed_kbs,
        query_text=payload.query,
        mode=payload.mode,
        document_ids=payload.document_ids,
        file_types=payload.file_types,
        version_numbers=payload.version_numbers,
        tags=payload.tags,
    )

    reranked = get_reranker().rerank(payload.query, res.candidates, top_k=payload.limit) if res.candidates else []

    diagnostics: dict[str, object] | None = None
    if payload.include_diagnostics and has_permission(ctx.role, Permission.SEARCH_DIAGNOSTICS):
        diagnostics = {
            "original_query": payload.query,
            "vector_results": res.vector_hits,
            "keyword_results": res.keyword_hits,
            "fusion_results": res.fused_hits,
            "reranked_chunk_ids": [str(c.chunk_id) for c in reranked],
            "retrieval_ms": res.retrieval_ms,
        }

    return SearchResponse(
        query=payload.query,
        mode=payload.mode,
        total_hits=len(reranked),
        retrieval_ms=res.retrieval_ms,
        hits=[
            SearchHitResponse(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_version_id=c.document_version_id,
                knowledge_base_id=c.knowledge_base_id,
                document_title=c.document_title,
                file_extension=c.file_extension,
                version_number=c.version_number,
                excerpt=c.content[:500],
                page_number=c.page_number,
                section_ref=c.section_ref,
                heading_hierarchy=c.heading_hierarchy,
                vector_score=c.vector_score,
                keyword_score=c.keyword_score,
                rrf_score=c.rrf_score,
                rerank_score=c.rerank_score,
            )
            for c in reranked
        ],
        diagnostics=diagnostics,
    )
