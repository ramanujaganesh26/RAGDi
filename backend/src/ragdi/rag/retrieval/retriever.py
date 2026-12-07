"""Tenant-aware dense vector, PostgreSQL full-text keyword, and Reciprocal Rank Fusion retrieval."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.core.config import get_settings
from ragdi.core.database import set_tenant_context_async
from ragdi.rag.embeddings.providers import get_embedding_service


@dataclass
class RetrievedCandidate:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_version_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    document_title: str
    file_extension: str
    version_number: int
    content: str
    parent_content: str | None = None
    page_number: int | None = None
    section_ref: str | None = None
    heading_hierarchy: list[str] = field(default_factory=list)
    vector_score: float | None = None
    keyword_score: float | None = None
    rrf_score: float = 0.0
    rerank_score: float | None = None


@dataclass
class RetrievalResult:
    candidates: list[RetrievedCandidate]
    vector_hits: list[dict[str, object]]
    keyword_hits: list[dict[str, object]]
    fused_hits: list[dict[str, object]]
    retrieval_ms: int


def _build_filter_clause(
    *,
    authorized_kb_ids: list[uuid.UUID],
    document_ids: list[uuid.UUID] | None,
    file_types: list[str] | None,
    version_numbers: list[int] | None,
    tags: list[str] | None,
) -> tuple[str, dict[str, object]]:
    clauses = [
        "dc.organization_id = :org_id",
        "d.organization_id = :org_id",
        "d.deleted_at IS NULL",
        "dv.is_active_index = true",
        "dc.is_parent_only = false",
        "dc.knowledge_base_id = ANY(:kb_ids)",
    ]
    params: dict[str, object] = {"kb_ids": authorized_kb_ids}
    if document_ids:
        clauses.append("dc.document_id = ANY(:doc_ids)")
        params["doc_ids"] = document_ids
    if file_types:
        clauses.append("d.file_extension = ANY(:file_types)")
        params["file_types"] = [ft.lower().lstrip(".") for ft in file_types]
    if version_numbers:
        clauses.append("dv.version_number = ANY(:version_numbers)")
        params["version_numbers"] = version_numbers
    if tags:
        clauses.append("d.tags ?| :tags")
        params["tags"] = tags
    return " AND ".join(clauses), params


async def dense_vector_search(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    authorized_kb_ids: list[uuid.UUID],
    query_text: str,
    top_k: int = 40,
    document_ids: list[uuid.UUID] | None = None,
    file_types: list[str] | None = None,
    version_numbers: list[int] | None = None,
    tags: list[str] | None = None,
) -> list[RetrievedCandidate]:
    if not authorized_kb_ids:
        return []
    await set_tenant_context_async(session, organization_id)

    embed_service = get_embedding_service()
    query_vec = embed_service.embed_query(query_text)
    vec_literal = "[" + ",".join(f"{x:.8f}" for x in query_vec) + "]"

    where_sql, params = _build_filter_clause(
        authorized_kb_ids=authorized_kb_ids,
        document_ids=document_ids,
        file_types=file_types,
        version_numbers=version_numbers,
        tags=tags,
    )
    params.update(
        {
            "org_id": organization_id,
            "qvec": vec_literal,
            "model": embed_service.model_name,
            "dims": embed_service.dimensions,
            "limit": top_k,
        }
    )

    dims = embed_service.dimensions
    # Cast to fixed vector(dims) so PostgreSQL can utilize partial HNSW expression indexes
    vec_cast = f"ce.embedding::vector({dims})" if dims in {384, 768, 1536} else "ce.embedding"
    qvec_cast = f"CAST(:qvec AS vector({dims}))" if dims in {384, 768, 1536} else "CAST(:qvec AS vector)"

    sql = text(
        f"""
        SELECT
            dc.id AS chunk_id,
            dc.document_id,
            dc.document_version_id,
            dc.knowledge_base_id,
            d.title AS document_title,
            d.file_extension,
            dv.version_number,
            dc.content,
            parent.content AS parent_content,
            dc.page_number,
            dc.section_ref,
            dc.heading_hierarchy,
            1.0 - ({vec_cast} <=> {qvec_cast}) AS vector_score
        FROM chunk_embeddings ce
        JOIN document_chunks dc ON dc.id = ce.chunk_id AND dc.organization_id = ce.organization_id
        LEFT JOIN document_chunks parent
            ON parent.id = dc.parent_chunk_id AND parent.organization_id = dc.organization_id
        JOIN document_versions dv
            ON dv.id = dc.document_version_id AND dv.organization_id = dc.organization_id
        JOIN documents d ON d.id = dc.document_id AND d.organization_id = dc.organization_id
        WHERE {where_sql}
          AND ce.organization_id = :org_id
          AND ce.embedding_model = :model
          AND ce.dimensions = :dims
          AND ce.is_active = true
        ORDER BY {vec_cast} <=> {qvec_cast} ASC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, params)).mappings().all()
    return [
        RetrievedCandidate(
            chunk_id=row["chunk_id"],
            document_id=row["document_id"],
            document_version_id=row["document_version_id"],
            knowledge_base_id=row["knowledge_base_id"],
            document_title=str(row["document_title"]),
            file_extension=str(row["file_extension"]),
            version_number=int(row["version_number"]),
            content=str(row["content"]),
            parent_content=str(row["parent_content"]) if row["parent_content"] else None,
            page_number=row["page_number"],
            section_ref=row["section_ref"],
            heading_hierarchy=list(row["heading_hierarchy"] or []),
            vector_score=float(row["vector_score"]),
        )
        for row in rows
    ]


async def keyword_fts_search(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    authorized_kb_ids: list[uuid.UUID],
    query_text: str,
    top_k: int = 40,
    document_ids: list[uuid.UUID] | None = None,
    file_types: list[str] | None = None,
    version_numbers: list[int] | None = None,
    tags: list[str] | None = None,
) -> list[RetrievedCandidate]:
    if not authorized_kb_ids or not query_text.strip():
        return []
    await set_tenant_context_async(session, organization_id)

    where_sql, params = _build_filter_clause(
        authorized_kb_ids=authorized_kb_ids,
        document_ids=document_ids,
        file_types=file_types,
        version_numbers=version_numbers,
        tags=tags,
    )
    params.update({"org_id": organization_id, "query_text": query_text, "limit": top_k})

    sql = text(
        f"""
        SELECT
            dc.id AS chunk_id,
            dc.document_id,
            dc.document_version_id,
            dc.knowledge_base_id,
            d.title AS document_title,
            d.file_extension,
            dv.version_number,
            dc.content,
            parent.content AS parent_content,
            dc.page_number,
            dc.section_ref,
            dc.heading_hierarchy,
            ts_rank_cd(dc.search_vector, websearch_to_tsquery('english', :query_text)) AS keyword_score
        FROM document_chunks dc
        LEFT JOIN document_chunks parent
            ON parent.id = dc.parent_chunk_id AND parent.organization_id = dc.organization_id
        JOIN document_versions dv
            ON dv.id = dc.document_version_id AND dv.organization_id = dc.organization_id
        JOIN documents d ON d.id = dc.document_id AND d.organization_id = dc.organization_id
        WHERE {where_sql}
          AND dc.search_vector @@ websearch_to_tsquery('english', :query_text)
        ORDER BY keyword_score DESC
        LIMIT :limit
        """
    )
    rows = (await session.execute(sql, params)).mappings().all()
    if not rows:
        # Trigram/ILIKE fallback for exact identifiers, codes, or alphanumeric tokens
        tokens = [t for t in query_text.split() if len(t) >= 3][:4]
        if tokens:
            like_clauses = " OR ".join(f"dc.content ILIKE :tok_{i}" for i in range(len(tokens)))
            for i, tok in enumerate(tokens):
                params[f"tok_{i}"] = f"%{tok}%"
            fallback_sql = text(
                f"""
                SELECT
                    dc.id AS chunk_id,
                    dc.document_id,
                    dc.document_version_id,
                    dc.knowledge_base_id,
                    d.title AS document_title,
                    d.file_extension,
                    dv.version_number,
                    dc.content,
                    parent.content AS parent_content,
                    dc.page_number,
                    dc.section_ref,
                    dc.heading_hierarchy,
                    0.1 AS keyword_score
                FROM document_chunks dc
                LEFT JOIN document_chunks parent
                    ON parent.id = dc.parent_chunk_id AND parent.organization_id = dc.organization_id
                JOIN document_versions dv
                    ON dv.id = dc.document_version_id AND dv.organization_id = dc.organization_id
                JOIN documents d ON d.id = dc.document_id AND d.organization_id = dc.organization_id
                WHERE {where_sql} AND ({like_clauses})
                LIMIT :limit
                """
            )
            rows = (await session.execute(fallback_sql, params)).mappings().all()

    return [
        RetrievedCandidate(
            chunk_id=row["chunk_id"],
            document_id=row["document_id"],
            document_version_id=row["document_version_id"],
            knowledge_base_id=row["knowledge_base_id"],
            document_title=str(row["document_title"]),
            file_extension=str(row["file_extension"]),
            version_number=int(row["version_number"]),
            content=str(row["content"]),
            parent_content=str(row["parent_content"]) if row["parent_content"] else None,
            page_number=row["page_number"],
            section_ref=row["section_ref"],
            heading_hierarchy=list(row["heading_hierarchy"] or []),
            keyword_score=float(row["keyword_score"]),
        )
        for row in rows
    ]


def reciprocal_rank_fusion(
    vector_candidates: list[RetrievedCandidate],
    keyword_candidates: list[RetrievedCandidate],
    *,
    rrf_k: int = 60,
    top_n: int = 30,
) -> list[RetrievedCandidate]:
    """Combine dense vector and keyword rankings via Reciprocal Rank Fusion."""
    merged: dict[uuid.UUID, RetrievedCandidate] = {}

    for rank, cand in enumerate(vector_candidates, start=1):
        entry = merged.get(cand.chunk_id)
        if entry is None:
            merged[cand.chunk_id] = cand
            entry = cand
        entry.vector_score = cand.vector_score
        entry.rrf_score += 1.0 / (rrf_k + rank)

    for rank, cand in enumerate(keyword_candidates, start=1):
        entry = merged.get(cand.chunk_id)
        if entry is None:
            merged[cand.chunk_id] = cand
            entry = cand
        entry.keyword_score = cand.keyword_score
        entry.rrf_score += 1.0 / (rrf_k + rank)

    ordered = sorted(merged.values(), key=lambda c: c.rrf_score, reverse=True)
    return ordered[:top_n]


async def retrieve_candidates(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    authorized_kb_ids: list[uuid.UUID],
    query_text: str,
    mode: Literal["vector", "keyword", "hybrid"] = "hybrid",
    document_ids: list[uuid.UUID] | None = None,
    file_types: list[str] | None = None,
    version_numbers: list[int] | None = None,
    tags: list[str] | None = None,
    vector_top_k: int | None = None,
    keyword_top_k: int | None = None,
    fusion_top_k: int | None = None,
) -> RetrievalResult:
    """Execute authorized vector, keyword, or hybrid RRF retrieval."""
    settings = get_settings()
    v_k = vector_top_k or settings.vector_top_k
    k_k = keyword_top_k or settings.keyword_top_k
    f_k = fusion_top_k or settings.fusion_top_k

    start = time.perf_counter()
    vector_hits: list[RetrievedCandidate] = []
    keyword_hits: list[RetrievedCandidate] = []

    if mode in {"vector", "hybrid"}:
        vector_hits = await dense_vector_search(
            session,
            organization_id=organization_id,
            authorized_kb_ids=authorized_kb_ids,
            query_text=query_text,
            top_k=v_k,
            document_ids=document_ids,
            file_types=file_types,
            version_numbers=version_numbers,
            tags=tags,
        )

    if mode in {"keyword", "hybrid"}:
        keyword_hits = await keyword_fts_search(
            session,
            organization_id=organization_id,
            authorized_kb_ids=authorized_kb_ids,
            query_text=query_text,
            top_k=k_k,
            document_ids=document_ids,
            file_types=file_types,
            version_numbers=version_numbers,
            tags=tags,
        )

    if mode == "vector":
        fused = vector_hits[:f_k]
        for idx, c in enumerate(fused, start=1):
            c.rrf_score = 1.0 / (60 + idx)
    elif mode == "keyword":
        fused = keyword_hits[:f_k]
        for idx, c in enumerate(fused, start=1):
            c.rrf_score = 1.0 / (60 + idx)
    else:
        fused = reciprocal_rank_fusion(vector_hits, keyword_hits, top_n=f_k)

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    return RetrievalResult(
        candidates=fused,
        vector_hits=[
            {"chunk_id": str(c.chunk_id), "document_title": c.document_title, "score": c.vector_score}
            for c in vector_hits[:10]
        ],
        keyword_hits=[
            {"chunk_id": str(c.chunk_id), "document_title": c.document_title, "score": c.keyword_score}
            for c in keyword_hits[:10]
        ],
        fused_hits=[
            {"chunk_id": str(c.chunk_id), "document_title": c.document_title, "rrf_score": round(c.rrf_score, 5)}
            for c in fused[:10]
        ],
        retrieval_ms=elapsed_ms,
    )
