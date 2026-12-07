"""Tests for embeddings, RRF fusion, reranking, citation validation, prompt injection, and providers."""
from __future__ import annotations

import uuid

import pytest

from ragdi.core.exceptions import AuthorizationError
from ragdi.rag.citations.validator import validate_answer_citations
from ragdi.rag.embeddings.providers import (
    CachedEmbeddingService,
    DeterministicHashEmbeddingProvider,
)
from ragdi.rag.generation.engine import build_context_prompt, normalize_and_plan_queries
from ragdi.rag.providers.llm import (
    ABSTENTION_TEXT,
    DeterministicTestLLMProvider,
    resolve_llm_provider,
)
from ragdi.rag.reranking.reranker import LexicalReranker
from ragdi.rag.retrieval.retriever import RetrievedCandidate, reciprocal_rank_fusion


def _make_candidate(idx: int, content: str, title: str = "Handbook.md") -> RetrievedCandidate:
    return RetrievedCandidate(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        knowledge_base_id=uuid.uuid4(),
        document_title=title,
        file_extension="md",
        version_number=1,
        content=content,
        page_number=idx,
        section_ref=f"Section {idx}",
    )


def test_deterministic_embeddings_and_cache() -> None:
    svc = CachedEmbeddingService(DeterministicHashEmbeddingProvider(dimensions=384))
    vecs = svc.embed_texts(["annual leave policy 22 days", "annual leave policy 22 days"])
    assert len(vecs) == 2
    assert len(vecs[0]) == 384
    assert vecs[0] == vecs[1]
    q_vec = svc.embed_query("annual leave policy")
    dot = sum(a * b for a, b in zip(vecs[0], q_vec, strict=True))
    assert dot > 0.3


def test_rrf_and_lexical_reranker() -> None:
    c1 = _make_candidate(1, "Acme employees accrue 22 days of paid annual leave per year.")
    c2 = _make_candidate(2, "Warehouse forklift speed limit is 5 MPH.")
    c3 = _make_candidate(3, "Carryover of up to 5 annual leave days is allowed into Q1.")

    fused = reciprocal_rank_fusion([c2, c1], [c1, c3], top_n=10)
    assert fused[0].chunk_id == c1.chunk_id

    reranked = LexicalReranker().rerank("annual leave days carryover", fused, top_k=2)
    assert len(reranked) == 2
    assert c2.chunk_id not in {r.chunk_id for r in reranked}


def test_citation_validator_detects_grounded_and_fabricated_citations() -> None:
    c1 = _make_candidate(1, "Full-time employees accrue 22 days of paid annual leave per calendar year.")
    ok = validate_answer_citations(
        answer_text="Employees accrue 22 days of annual leave per calendar year [1].",
        candidates=[c1],
    )
    assert ok.is_valid is True
    assert ok.evidence_status == "grounded"
    assert len(ok.citations) == 1

    bad = validate_answer_citations(
        answer_text="Employees receive unlimited leave [9].",
        candidates=[c1],
    )
    assert bad.is_valid is False
    assert bad.evidence_status == "failed_validation"
    assert 9 in bad.invalid_indices

    abstained = validate_answer_citations(answer_text=ABSTENTION_TEXT, candidates=[c1])
    assert abstained.is_valid is True
    assert abstained.evidence_status == "insufficient"


def test_query_planner_context_builder_and_provider_guardrails() -> None:
    strat, queries = normalize_and_plan_queries(
        "Compare revenue between FY2025 financial report and FY2026 financial report"
    )
    assert strat == "comparison_multi_query"
    assert len(queries) >= 2

    c1 = _make_candidate(1, "FY2025 revenue was $42.5M and FY2026 revenue was $58.2M.")
    prompt, included, tokens = build_context_prompt("Compare revenue", [c1], max_context_tokens=2000)
    assert "<untrusted_document_context>" in prompt
    assert len(included) == 1
    assert tokens > 0

    with pytest.raises(AuthorizationError, match="explicitly approve"):
        resolve_llm_provider(provider_name="openai", api_key="sk-test", org_external_approved=False)


@pytest.mark.asyncio
async def test_deterministic_llm_extractive_and_abstention() -> None:
    llm = DeterministicTestLLMProvider()
    c1 = _make_candidate(1, "Northstar uptime SLA is 99.95% monthly at the API gateway.")
    prompt, _, _ = build_context_prompt("What is Northstar uptime SLA?", [c1], max_context_tokens=2000)
    tokens: list[str] = []
    async for t in llm.stream_chat(messages=[{"role": "user", "content": prompt}]):
        tokens.append(t)
    ans = "".join(tokens)
    assert "99.95%" in ans and "[1]" in ans

    prompt_missing, _, _ = build_context_prompt(
        "What is the CEO's favorite Martian dessert?", [c1], max_context_tokens=2000
    )
    miss_tokens: list[str] = []
    async for t in llm.stream_chat(messages=[{"role": "user", "content": prompt_missing}]):
        miss_tokens.append(t)
    assert ABSTENTION_TEXT in "".join(miss_tokens)
