# RAGDi Implementation Plan

## Phase Roadmap
1. **Phase 1 — Workspace inspection and architecture**: Inspect host tools/ports/hardware; define architecture, threat model, plan, and baseline docs.
2. **Phase 2 — Monorepo initialization and infrastructure**: Scaffold `backend/`, `frontend/`, `infrastructure/`, `monitoring/`, `scripts/`, `evaluations/`, `demo-data/`, `docs/`, and `docker-compose.yml`.
3. **Phase 3 — Database schema and migrations**: Normalized SQLAlchemy 2.x models, Alembic migrations, `pgvector` extension, GIN FTS, partial HNSW indexes, and PostgreSQL RLS policies for `ragdi_app`.
4. **Phase 4 — Core document storage and ingestion**: S3/MinIO storage client, secure upload validation, hashing, versioning, Docling & fallback parsers, Celery ingestion pipeline.
5. **Phase 5 — Chunking and embeddings**: Recursive, heading-aware, table-aware, and parent-child chunking; provider-independent embedding engine (`bge-small-en-v1.5`, deterministic fixture, OpenAI).
6. **Phase 6 — Baseline vector retrieval**: Tenant/KB-filtered `pgvector` cosine retrieval and exact fallback.
7. **Phase 7 — Hybrid retrieval and reranking**: PostgreSQL `tsvector` keyword retrieval, Reciprocal Rank Fusion, Cross-Encoder reranking (`ms-marco-MiniLM-L-6-v2`).
8. **Phase 8 — LLM providers and grounded answers**: Unified streaming interface for Ollama, OpenAI, Gemini, plus deterministic test provider; versioned untrusted-context system prompt; SSE streaming.
9. **Phase 9 — Citation validation**: Claim-to-chunk verification, evidence availability status, abstention enforcement, provisional vs validated SSE events.
10. **Phase 10 — Authentication and tenant isolation**: Argon2id, JWT + rotating HTTP-only refresh cookies, reuse detection, CSRF, rate limiting, email verification/reset, 5-role RBAC, KB permissions, cross-tenant tests.
11. **Phase 11 — Frontend design system**: Vite + React + TypeScript strict + Tailwind + Radix primitives, light/dark themes, Linear/Notion-inspired 3-panel shell, command palette.
12. **Phase 12 — AI assistant and document management UI**: Streaming chat workspace, markdown/table/code rendering, PDF.js & structured citation inspector, drag-and-drop bulk upload, ingestion tracker, document details.
13. **Phase 13 — Knowledge bases and intelligent search**: KB/collection management, hybrid search UI with highlighting & filters, admin retrieval diagnostics.
14. **Phase 14 — Advanced RAG capabilities**: Adaptive retrieval, multi-query, multi-hop bounded decomposition, corrective RAG, document comparison.
15. **Phase 15 — Administration and analytics**: Real backend analytics dashboard, team/roles/invitations, provider settings (encrypted keys), audit logs, system health.
16. **Phase 16 — Evaluation framework**: Synthetic Acme Corporation dataset (100+ questions across all categories), retrieval + generation + operational metrics, config comparisons, evaluation UI.
17. **Phase 17 — Security hardening**: Threat model verification, CSP/security headers, SSRF/path-traversal/prompt-injection defenses, secret redaction.
18. **Phase 18 — Testing and performance optimization**: 85%+ backend coverage, Vitest/RTL frontend tests, Playwright E2E, benchmark suite.
19. **Phase 19 — Observability and monitoring**: OpenTelemetry tracing, Prometheus metrics, Grafana dashboards, operational runbooks.
20. **Phase 20 — Docker, CI/CD and deployment documentation**: Multi-stage non-root Dockerfiles, Nginx reverse proxy, GitHub Actions CI/CD, AWS Terraform & docs.
21. **Phase 21 — License audit and final verification**: `THIRD_PARTY_NOTICES.md`, SBOM, vulnerability/license audit, live verification, screenshots, `FINAL_REPORT.md`.
