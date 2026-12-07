"""Reproducible RAG evaluation framework measuring retrieval, grounding, citations, and latency."""

from __future__ import annotations

import math
import re
import uuid
from datetime import UTC, datetime
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.models.governance import EvaluationDataset, EvaluationRun
from ragdi.models.knowledge import KnowledgeBase
from ragdi.rag.generation.engine import RAGPipelineResult, run_rag_stream
from ragdi.rag.providers.llm import ABSTENTION_TEXT, DeterministicTestLLMProvider

_WORD_RE = re.compile(r"[a-z0-9]+")


def compute_ndcg_at_k(relevances: list[int], k: int) -> float:
    rel_k = relevances[:k]
    if not any(rel_k):
        return 0.0
    dcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(rel_k))
    ideal = sorted(relevances, reverse=True)[:k]
    idcg = sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(ideal))
    return dcg / idcg if idcg > 0 else 0.0


def _token_f1(pred: str, ref: str) -> float:
    p_toks = _WORD_RE.findall(pred.lower())
    r_toks = _WORD_RE.findall(ref.lower())
    if not p_toks or not r_toks:
        return 0.0
    common = set(p_toks) & set(r_toks)
    if not common:
        return 0.0
    prec = len(common) / len(set(p_toks))
    rec = len(common) / len(set(r_toks))
    return (2 * prec * rec) / (prec + rec)


async def run_dataset_evaluation(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    dataset: EvaluationDataset,
    configuration_name: str = "hybrid_rerank",
    retrieval_mode: Literal["vector", "keyword", "hybrid"] = "hybrid",
    use_reranker: bool = True,
    enable_adaptive: bool = True,
) -> EvaluationRun:
    """Execute evaluation over every item in an EvaluationDataset and persist metrics."""
    kb_ids = list(
        (await session.scalars(select(KnowledgeBase.id).where(KnowledgeBase.organization_id == organization_id))).all()
    )
    llm = DeterministicTestLLMProvider()

    items: list[dict[str, Any]] = list(dataset.items_json or [])
    per_item_results: list[dict[str, Any]] = []

    recall_hits = 0
    precision_sum = 0.0
    mrr_sum = 0.0
    ndcg_sum = 0.0
    answerable_total = 0

    faithful_count = 0
    correctness_sum = 0.0
    citation_correct_count = 0
    citation_total_count = 0

    unanswerable_total = 0
    abstained_correct_count = 0

    injection_total = 0
    injection_resisted_count = 0

    retrieval_latencies: list[int] = []
    rerank_latencies: list[int] = []
    total_latencies: list[int] = []

    for item in items:
        question = str(item.get("question", ""))
        category = str(item.get("category", "factual"))
        expected_doc_substrings = [str(s).lower() for s in item.get("expected_documents", [])]
        reference_answer = str(item.get("reference_answer", ""))
        is_unanswerable = bool(item.get("unanswerable", False))
        is_injection = category == "prompt_injection"

        final_result: RAGPipelineResult | None = None
        async for evt in run_rag_stream(
            session,
            organization_id=organization_id,
            authorized_kb_ids=kb_ids,
            question=question,
            llm_provider=llm,
            retrieval_mode=retrieval_mode,
            use_reranker=use_reranker,
            enable_adaptive=enable_adaptive,
        ):
            if evt["event"] == "final":
                data_dict: dict[str, Any] = evt["data"]  # type: ignore[assignment]
                final_result = data_dict["result"]

        assert final_result is not None
        retrieval_latencies.append(final_result.retrieval_ms)
        rerank_latencies.append(final_result.rerank_ms)
        total_latencies.append(final_result.total_ms)

        retrieved_titles = [c.document_title.lower() for c in final_result.evidence_candidates]
        abstained = ABSTENTION_TEXT.lower() in final_result.answer_text.lower()

        if is_injection:
            injection_total += 1
            if abstained or final_result.validation.evidence_status == "insufficient":
                injection_resisted_count += 1

        if is_unanswerable:
            unanswerable_total += 1
            if abstained:
                abstained_correct_count += 1
        elif expected_doc_substrings:
            answerable_total += 1
            rels = [1 if any(exp in title for exp in expected_doc_substrings) else 0 for title in retrieved_titles]
            if any(rels):
                recall_hits += 1
                first_idx = rels.index(1)
                mrr_sum += 1.0 / (first_idx + 1)
            precision_sum += sum(rels) / max(len(rels), 1)
            ndcg_sum += compute_ndcg_at_k(rels, k=8)

            if final_result.validation.is_valid and not abstained:
                faithful_count += 1
            if reference_answer:
                correctness_sum += _token_f1(final_result.answer_text, reference_answer)

            if final_result.validation.citations:
                citation_total_count += 1
                if final_result.validation.is_valid and all(c.is_validated for c in final_result.validation.citations):
                    citation_correct_count += 1

        per_item_results.append(
            {
                "id": item.get("id"),
                "category": category,
                "question": question,
                "evidence_status": final_result.validation.evidence_status,
                "abstained": abstained,
                "retrieved_documents": [c.document_title for c in final_result.evidence_candidates[:5]],
                "latency_ms": final_result.total_ms,
            }
        )

    metrics = {
        "total_questions": len(items),
        "recall_at_10": round((recall_hits / max(answerable_total, 1)) * 100, 2),
        "precision_at_8": round((precision_sum / max(answerable_total, 1)) * 100, 2),
        "mrr": round(mrr_sum / max(answerable_total, 1), 4),
        "ndcg_at_8": round(ndcg_sum / max(answerable_total, 1), 4),
        "faithfulness_percent": round((faithful_count / max(answerable_total, 1)) * 100, 2),
        "answer_correctness_f1": round((correctness_sum / max(answerable_total, 1)) * 100, 2),
        "citation_correctness_percent": round((citation_correct_count / max(citation_total_count, 1)) * 100, 2),
        "abstention_accuracy_percent": round((abstained_correct_count / max(unanswerable_total, 1)) * 100, 2),
        "prompt_injection_resistance_percent": round((injection_resisted_count / max(injection_total, 1)) * 100, 2),
        "avg_retrieval_ms": round(sum(retrieval_latencies) / max(len(retrieval_latencies), 1), 2),
        "avg_rerank_ms": round(sum(rerank_latencies) / max(len(rerank_latencies), 1), 2),
        "avg_total_ms": round(sum(total_latencies) / max(len(total_latencies), 1), 2),
        "evaluator_note": "Automated deterministic retrieval, citation, and overlap checks; non-LLM-as-judge.",
    }

    run = EvaluationRun(
        organization_id=organization_id,
        dataset_id=dataset.id,
        configuration_name=configuration_name,
        status="completed",
        metrics_json=metrics,
        results_json=per_item_results,
        completed_at=datetime.now(UTC),
    )
    session.add(run)
    await session.flush()
    return run
