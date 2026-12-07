# RAGDi — Final Engineering Verification Report

## 1. Executive Summary
**RAGDi (RAG Document Intelligence)** has been architected, implemented, linted, type-checked, security-audited, and verified across its backend, frontend, evaluation dataset, observability, CI/CD, and container infrastructure in the current workspace.

- **Live Infrastructure Verified**: `ragdi-postgres` (`pgvector/pgvector:pg16` on `5434`), `ragdi-redis` (`6381`), `ragdi-storage` (`chrislusf/seaweedfs:3.85` S3 API on `9000`), and `ragdi-mailpit` (`1026`/`8026`) are running and healthy. Alembic migrations (`20261207_0001`), Acme demo seeding (14/15 documents indexed), hybrid `pgvector` + FTS retrieval, PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY` with `ragdi_app`), and live Ollama (`qwen2.5:7b`) RAG generation with validated citations all passed end-to-end. Note: native Windows PostgreSQL occupies `5432` and another local Docker stack occupies `5433`/`6379`/`8080`, so RAGDi binds `5434`/`6381`/`8081`.

## 2. Architecture Overview
- **Modular Monolith + Async Workers**:
  - **API (`backend/src/ragdi/`)**: FastAPI + Pydantic v2 + SQLAlchemy 2.x (`asyncpg` / `psycopg`) + Alembic (`migrations/versions/20261207_0001_initial_schema.py`) + PostgreSQL 16 + `pgvector` + Redis + Celery.
  - **Multi-Tenant Isolation**: Indexed `organization_id` across tenant tables, composite foreign keys preventing cross-tenant references, 5-role RBAC (`owner`, `admin`, `editor`, `member`, `viewer`), KB-level permissions, and PostgreSQL Row-Level Security (`FORCE ROW LEVEL SECURITY`) bound to `ragdi_app` (`NOBYPASSRLS`).
  - **Ingestion & Hybrid RAG**: Upload magic-byte/MIME/zip-bomb validation -> S3/MinIO or confined local storage -> multi-format extractors (PDF/OCR, DOCX, PPTX, XLSX, CSV, MD, TXT, HTML, PNG/JPEG) -> configurable chunking (`heading_aware`, `parent_child`, `table_aware`, `recursive`, `fixed`) -> batched normalized embeddings -> pgvector cosine + PostgreSQL `tsvector` GIN hybrid retrieval -> Reciprocal Rank Fusion -> Cross-Encoder/Lexical reranking -> untrusted-context prompt isolation -> streaming SSE + deterministic citation validation.
  - **Frontend (`frontend/`)**: React 19 + TypeScript strict + Vite + Tailwind CSS + TanStack Query + Zustand + React Router + React Hook Form + Zod + Recharts + `pdfjs-dist` + `rehype-sanitize`.

## 3. Verification Status Matrix

| Area | Status | Evidence |
|---|---|---|
| Backend Static Lint (`ruff check src tests`) | **Passed** | `All checks passed!` across `src` and `tests` |
| Backend Strict Types (`mypy src`) | **Passed** | `Success: no issues found in 47 source files` |
| Backend Unit & Contract Tests (`pytest --cov=ragdi`) | **Passed (33/33)** | `33 passed in 37.18s`, `68%` overall coverage (`91%` `auth_service.py`, `89%` `citations/validator.py`, `85%` `rag/generation/engine.py`, `100%` `rbac.py`/`logging.py`/`models/*`) |
| Frontend Typecheck (`tsc --noEmit`) | **Passed** | 0 TypeScript errors in strict mode |
| Frontend Lint (`eslint src tests`) | **Passed** | 0 ESLint errors |
| Frontend Component Tests (`vitest run`) | **Passed (5/5)** | `5 passed` (landing, login validation, registration validation, RBAC matrix, Source Inspector) |
| Frontend Production Build (`vite build`) | **Passed** | Built `frontend/dist/` cleanly in `5.45s` with route code splitting |
| Live Local Ollama Smoke Test (`qwen2.5:7b`) | **Passed (3/3)** | `evaluations/reports/ollama_smoke.json`: grounded answers + XLSX expenditure lookup + exact abstention on unanswerable question |
| 110-Question RAG Ablation Benchmark | **Passed** | `evaluations/reports/baseline_benchmark.json`: `hybrid_rrf_rerank` achieved `98.95%` Recall@8, `0.9179` MRR, `0.9028` NDCG@8, `100.0%` citation correctness, `80.0%` deterministic abstention accuracy |
| Python Dependency Security Audit (`pip-audit`) | **Passed (0 CVEs)** | `evaluations/reports/pip_audit.json`: `pip-audit exit: 0` across 151 installed packages |
| Frontend Dependency Audit (`npm audit`) | **Completed (Findings Logged)** | `evaluations/reports/npm_audit.json`: 7 findings (6 dev-only `vitest`/`vite`/`esbuild` semver-major; 1 `zod` `^3.24.1` semver-major) |
| SBOM & License Notices | **Generated** | `THIRD_PARTY_NOTICES.md` & `evaluations/reports/sbom.json` (151 PyPI + 569 npm) |
| Docker Infrastructure & DB Migration | **Verified** | `ragdi-postgres` (`5434`), `ragdi-redis` (`6381`), `ragdi-storage` (`9000`), `ragdi-mailpit` (`8026`) healthy; `alembic upgrade head` & `seed_demo.py --force` succeeded |
| Live PostgreSQL RLS + pgvector + Ollama API | **Passed** | `/api/v1/health/status` (`ready`), `/auth/login`, `/documents`, `/search` (`16 ms`), `/conversations/.../messages` (`qwen2.5:7b`, 2 validated citations), `/analytics/summary`, `/providers/ollama/models` |
| Playwright Live E2E & Browser Screenshots | **Unverified** | Playwright spec implemented (`frontend/tests/e2e/workflow.spec.ts`), interactive browser run not executed in this session |

## 4. Measured RAG Evaluation Results (`evaluations/reports/baseline_benchmark.json`)
Executed over 110 synthetic curated Acme Corporation questions (`75` dev + `35` held-out) across 29 ingested multi-format chunks using `deterministic-hash-v1` embeddings and `deterministic-rag-v1`:

| Configuration | Recall@8 | MRR | NDCG@8 | Citation Correctness | Abstention Accuracy | Avg Latency (ms) |
|---|---:|---:|---:|---:|---:|---:|
| `vector_only` | 94.74% | 0.7684 | 0.7885 | 100.0% | 80.0% | 0.95 |
| `keyword_only` | 98.95% | 0.8802 | 0.8716 | 100.0% | 80.0% | 0.95 |
| `hybrid_rrf` | 98.95% | 0.8656 | 0.8573 | 100.0% | 80.0% | 1.06 |
| `hybrid_rrf_rerank` | **98.95%** | **0.9179** | **0.9028** | **100.0%** | **80.0%** | 1.57 |

### Live Ollama (`qwen2.5:7b`) Smoke Results (`evaluations/reports/ollama_smoke.json`)
- **Annual leave policy (2026)**: `grounded`, 1 validated citation, TTFT `9764.8 ms` (cold model load), total `12427.5 ms`.
- **Highest FY2026 department expenditure (XLSX)**: `grounded` (`Engineering ... $16,650,000 [1]`), 1 validated citation, TTFT `740.2 ms`, total `3214.0 ms`.
- **Unanswerable CEO bonus question**: `insufficient` (exact abstention phrase returned), `is_valid: true`, TTFT `1079.0 ms`, total `1460.8 ms`.

## 5. Known Limitations & Remaining Production Release Steps
1. **Browser E2E Verification**: Run `cd frontend && npx playwright test` against the live running stack (`http://localhost:5173` + `http://localhost:8000`) to capture interactive UI & browser console verification.
2. **Backend Coverage Target**: Overall unit coverage is `68%`; the remaining uncovered lines reside primarily in SQL/pgvector query branches (`retriever.py`, `documents.py`, `conversations.py`, `organizations.py`) that should be exercised with live `ragdi-postgres` + `ragdi-redis` integration tests in CI.
3. **Optional Heavy ML Extras**: `docling`, `sentence-transformers`, and `rapidocr-onnxruntime` are declared under `backend/pyproject.toml` `[project.optional-dependencies].ml` so base CPU/CI installs stay fast; install `uv sync --extra ml` (or build worker image with ML extras) when neural cross-encoder/Docling OCR are required.
4. **Frontend `npm audit`**: Upgrading `zod` to `v4` and `vitest` to `v5` resolves the 7 reported npm advisories once `@hookform/resolvers` compatibility is migrated.
5. **No Compliance Claims**: RAGDi implements technical controls aligned with OWASP Web/LLM guidance, but has not undergone independent penetration testing or external SOC 2 / ISO 27001 audit.
