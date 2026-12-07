"""Reproducible in-memory RAG evaluation & latency benchmark over the Acme Corporation corpus.

Measures Vector-only, Keyword-only, Hybrid (RRF), and Hybrid + Reranker ablations across all
110 dev + held-out questions without fabricating any scores.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from ragdi.ingestion.chunking.engine import chunk_extracted_document  # noqa: E402
from ragdi.ingestion.extractors.parsers import extract_document_bytes  # noqa: E402
from ragdi.rag.citations.validator import validate_answer_citations  # noqa: E402
from ragdi.rag.embeddings.providers import DeterministicHashEmbeddingProvider  # noqa: E402
from ragdi.rag.evaluation.runner import _token_f1, compute_ndcg_at_k  # noqa: E402
from ragdi.rag.generation.engine import build_context_prompt, normalize_and_plan_queries  # noqa: E402
from ragdi.rag.providers.llm import ABSTENTION_TEXT, DeterministicTestLLMProvider  # noqa: E402
from ragdi.rag.reranking.reranker import LexicalReranker  # noqa: E402
from ragdi.rag.retrieval.retriever import RetrievedCandidate, reciprocal_rank_fusion  # noqa: E402

_WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass
class IndexedChunk:
    cand: RetrievedCandidate
    vector: list[float]
    tokens: set[str]


def build_inmemory_index() -> tuple[list[IndexedChunk], DeterministicHashEmbeddingProvider, float]:
    t0 = time.perf_counter()
    embedder = DeterministicHashEmbeddingProvider(dimensions=384)
    demo_dir = ROOT / "demo-data" / "acme-corp"
    indexed: list[IndexedChunk] = []

    for fpath in sorted(demo_dir.iterdir()):
        if not fpath.is_file():
            continue
        ext = fpath.suffix.lstrip(".").lower()
        extracted = extract_document_bytes(
            data=fpath.read_bytes(), extension=ext, filename=fpath.name, prefer_docling=False
        )
        chunks = chunk_extracted_document(
            extracted, strategy="heading_aware", chunk_size=512, chunk_overlap=80
        )
        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        kb_id = uuid.uuid4()
        texts = [c.content for c in chunks]
        vecs = embedder.embed_texts(texts) if texts else []
        for ch, vec in zip(chunks, vecs, strict=True):
            cand = RetrievedCandidate(
                chunk_id=ch.chunk_id,
                document_id=doc_id,
                document_version_id=ver_id,
                knowledge_base_id=kb_id,
                document_title=fpath.name,
                file_extension=ext,
                version_number=1,
                content=ch.content,
                page_number=ch.page_number,
                section_ref=ch.section_ref,
                heading_hierarchy=ch.heading_hierarchy,
            )
            indexed.append(
                IndexedChunk(cand=cand, vector=vec, tokens=set(_WORD_RE.findall(ch.content.lower())))
            )
    ingest_ms = (time.perf_counter() - t0) * 1000
    return indexed, embedder, ingest_ms


def _clone_cand(c: RetrievedCandidate, *, vector_score: float | None = None, keyword_score: float | None = None) -> RetrievedCandidate:
    return RetrievedCandidate(
        chunk_id=c.chunk_id,
        document_id=c.document_id,
        document_version_id=c.document_version_id,
        knowledge_base_id=c.knowledge_base_id,
        document_title=c.document_title,
        file_extension=c.file_extension,
        version_number=c.version_number,
        content=c.content,
        page_number=c.page_number,
        section_ref=c.section_ref,
        heading_hierarchy=c.heading_hierarchy,
        vector_score=vector_score,
        keyword_score=keyword_score,
    )


async def evaluate_config(
    *,
    name: str,
    mode: str,
    use_rerank: bool,
    index: list[IndexedChunk],
    embedder: DeterministicHashEmbeddingProvider,
    items: list[dict[str, object]],
) -> dict[str, object]:
    reranker = LexicalReranker()
    llm = DeterministicTestLLMProvider()

    ans_total = 0
    recall_hits = 0
    mrr_sum = 0.0
    ndcg_sum = 0.0
    faithful = 0
    f1_sum = 0.0
    cit_ok = 0
    cit_total = 0
    unans_total = 0
    abstain_ok = 0
    latencies: list[float] = []

    for item in items:
        q = str(item["question"])
        expected_docs = [str(d).lower() for d in item.get("expected_documents", [])]  # type: ignore[attr-defined]
        ref = str(item.get("reference_answer", ""))
        unans = bool(item.get("unanswerable", False))

        t_start = time.perf_counter()
        _, sub_queries = normalize_and_plan_queries(q, enable_adaptive=(mode == "hybrid"))
        merged: dict[uuid.UUID, RetrievedCandidate] = {}

        for sq in sub_queries:
            q_vec = embedder.embed_query(sq)
            q_toks = set(_WORD_RE.findall(sq.lower()))

            vec_ranked = sorted(
                [
                    _clone_cand(ic.cand, vector_score=sum(a * b for a, b in zip(q_vec, ic.vector, strict=True)))
                    for ic in index
                ],
                key=lambda c: c.vector_score or 0.0,
                reverse=True,
            )[:40]

            kw_scored = []
            for ic in index:
                overlap = len(q_toks & ic.tokens)
                if overlap > 0:
                    score = overlap / math.sqrt(max(len(ic.tokens), 1))
                    kw_scored.append(_clone_cand(ic.cand, keyword_score=score))
            kw_ranked = sorted(kw_scored, key=lambda c: c.keyword_score or 0.0, reverse=True)[:40]

            if mode == "vector":
                fused = vec_ranked[:30]
                for i, c in enumerate(fused, 1):
                    c.rrf_score = 1.0 / (60 + i)
            elif mode == "keyword":
                fused = kw_ranked[:30]
                for i, c in enumerate(fused, 1):
                    c.rrf_score = 1.0 / (60 + i)
            else:
                fused = reciprocal_rank_fusion(vec_ranked, kw_ranked, top_n=30)

            for cand in fused:
                prev = merged.get(cand.chunk_id)
                if prev is None or cand.rrf_score > prev.rrf_score:
                    merged[cand.chunk_id] = cand

        pool = sorted(merged.values(), key=lambda c: c.rrf_score, reverse=True)[:30]
        final_cands = reranker.rerank(q, pool, top_k=8) if use_rerank else pool[:8]

        prompt, used_cands, _ = build_context_prompt(q, final_cands, max_context_tokens=4096)
        toks: list[str] = []
        async for tok in llm.stream_chat(messages=[{"role": "user", "content": prompt}]):
            toks.append(tok)
        answer = "".join(toks).strip()
        val = validate_answer_citations(answer_text=answer, candidates=used_cands)
        latencies.append((time.perf_counter() - t_start) * 1000)

        abstained = ABSTENTION_TEXT.lower() in answer.lower()
        if unans:
            unans_total += 1
            if abstained:
                abstain_ok += 1
        elif expected_docs:
            ans_total += 1
            titles = [c.document_title.lower() for c in used_cands]
            rels = [1 if any(e in t for e in expected_docs) else 0 for t in titles]
            if any(rels):
                recall_hits += 1
                mrr_sum += 1.0 / (rels.index(1) + 1)
            ndcg_sum += compute_ndcg_at_k(rels, k=8)
            if val.is_valid and not abstained:
                faithful += 1
            if ref:
                f1_sum += _token_f1(answer, ref)
            if val.citations:
                cit_total += 1
                if val.is_valid:
                    cit_ok += 1

    return {
        "configuration": name,
        "questions": len(items),
        "recall_at_8_percent": round((recall_hits / max(ans_total, 1)) * 100, 2),
        "mrr": round(mrr_sum / max(ans_total, 1), 4),
        "ndcg_at_8": round(ndcg_sum / max(ans_total, 1), 4),
        "faithfulness_percent": round((faithful / max(ans_total, 1)) * 100, 2),
        "token_f1_percent": round((f1_sum / max(ans_total, 1)) * 100, 2),
        "citation_correctness_percent": round((cit_ok / max(cit_total, 1)) * 100, 2),
        "abstention_accuracy_percent": round((abstain_ok / max(unans_total, 1)) * 100, 2),
        "avg_latency_ms": round(sum(latencies) / max(len(latencies), 1), 2),
    }


async def main() -> None:
    index, embedder, ingest_ms = build_inmemory_index()
    dev = json.loads((ROOT / "evaluations" / "datasets" / "acme_dev_eval.json").read_text(encoding="utf-8"))
    heldout = json.loads((ROOT / "evaluations" / "datasets" / "acme_heldout_eval.json").read_text(encoding="utf-8"))
    all_items = dev["items"] + heldout["items"]

    configs = [
        ("vector_only", "vector", False),
        ("keyword_only", "keyword", False),
        ("hybrid_rrf", "hybrid", False),
        ("hybrid_rrf_rerank", "hybrid", True),
    ]
    results = []
    for name, mode, rerank in configs:
        res = await evaluate_config(
            name=name, mode=mode, use_rerank=rerank, index=index, embedder=embedder, items=all_items
        )
        results.append(res)

    report = {
        "corpus_chunks": len(index),
        "ingestion_ms": round(ingest_ms, 2),
        "embedding_provider": embedder.model_name,
        "llm_provider": "deterministic-rag-v1",
        "results": results,
    }
    out_path = ROOT / "evaluations" / "reports" / "baseline_benchmark.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
