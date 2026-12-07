# AI Evaluation Methodology

## Objectives
Measure retrieval effectiveness, answer grounding, citation integrity, abstention accuracy, and security resilience using reproducible benchmarks on synthetic Acme Corporation documents.

## Datasets (`evaluations/datasets/`)
- **Development Dataset** (`acme_dev_eval.json`) & **Held-Out Dataset** (`acme_heldout_eval.json`).
- 105+ curated questions across: direct factual, numerical, multi-document, multi-hop, multi-turn, table-based, scanned-document OCR, conflicting document versions, outdated versions, unanswerable questions, prompt injection, and cross-tenant isolation tests.
- All reference answers and supporting evidence excerpts are explicitly labeled as `synthetic_curated`.

## Metrics
1. **Retrieval**: Recall@K, Precision@K, Mean Reciprocal Rank (MRR), NDCG@K.
2. **Generation & Grounding**: Faithfulness (claim support ratio against retrieved chunks), Answer Correctness, Answer Relevance, Context Precision, Context Recall, Citation Correctness, Citation Completeness, Abstention Accuracy.
3. **Operational**: Retrieval latency, Reranking latency, TTFT, End-to-end duration, Token usage.

## Ablation Configurations
1. Vector-only retrieval
2. Keyword-only retrieval (PostgreSQL FTS)
3. Hybrid retrieval (Vector + Keyword + RRF)
4. Hybrid retrieval + Cross-Encoder reranking
5. Adaptive / Multi-Query / Corrective RAG
