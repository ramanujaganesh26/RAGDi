"""Live local Ollama RAG smoke test over Acme Corporation extracted chunks."""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "evaluations" / "benchmarks"))

from run_local_benchmark import build_inmemory_index  # noqa: E402
from ragdi.rag.citations.validator import validate_answer_citations  # noqa: E402
from ragdi.rag.generation.engine import SYSTEM_PROMPT, build_context_prompt  # noqa: E402
from ragdi.rag.providers.llm import OllamaLLMProvider  # noqa: E402
from ragdi.rag.reranking.reranker import LexicalReranker  # noqa: E402


async def main() -> None:
    index, embedder, _ = build_inmemory_index()
    reranker = LexicalReranker()
    llm = OllamaLLMProvider("http://127.0.0.1:11434", "qwen2.5:7b", timeout_seconds=60)
    healthy = await llm.health_check()
    if not healthy:
        print(json.dumps({"ollama_healthy": False}))
        return

    questions = [
        "What is Acme Corporation's annual leave policy in 2026?",
        "Which department has the highest total expenditure in FY2026?",
        "What is the CEO's exact bonus payout in 2026?",
    ]
    results = []
    for q in questions:
        q_vec = embedder.embed_query(q)
        ranked = sorted(
            [ic.cand for ic in index],
            key=lambda c: sum(a * b for a, b in zip(q_vec, next(ic.vector for ic in index if ic.cand.chunk_id == c.chunk_id), strict=True)),
            reverse=True,
        )[:12]
        top_cands = reranker.rerank(q, ranked, top_k=5)
        prompt, included, _ = build_context_prompt(q, top_cands, max_context_tokens=2048)

        t0 = time.perf_counter()
        ttft = None
        chunks: list[str] = []
        async for tok in llm.stream_chat(
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=300,
        ):
            if ttft is None:
                ttft = (time.perf_counter() - t0) * 1000
            chunks.append(tok)
        total_ms = (time.perf_counter() - t0) * 1000
        answer = "".join(chunks).strip()
        val = validate_answer_citations(answer_text=answer, candidates=included)
        results.append(
            {
                "question": q,
                "answer": answer,
                "evidence_status": val.evidence_status,
                "citations_validated": len(val.citations),
                "is_valid": val.is_valid,
                "ttft_ms": round(ttft or 0.0, 1),
                "total_ms": round(total_ms, 1),
            }
        )

    out = {"ollama_healthy": True, "model": "qwen2.5:7b", "results": results}
    out_path = ROOT / "evaluations" / "reports" / "ollama_smoke.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
