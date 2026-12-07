# AGENTS.md — RAGDi Engineering Guide

## Project Identity
- **Name**: RAGDi (RAG Document Intelligence)
- **Tagline**: From Documents to Intelligence.
- **Package**: `ragdi` (`backend/src/ragdi`)
- **Frontend**: `frontend/` (React + TypeScript strict + Vite + Tailwind CSS)

## Architectural Rules
1. **Modular Monolith**: Keep clean boundaries between `api/`, `auth/`, `services/`, `repositories/`, `models/`, `schemas/`, `ingestion/`, `rag/`, `workers/`, `storage/`, `security/`, and `observability/`.
2. **Strict Tenant Isolation**:
   - Every tenant-owned table includes `organization_id`.
   - Services and repositories require explicit `organization_id` scoping.
   - PostgreSQL Row-Level Security (RLS) is enabled for defense-in-depth; the application database role (`ragdi_app`) must never have `BYPASSRLS` or superuser privileges.
   - Retrieval (vector, keyword, reranking) and citation lookups must filter by authorized `organization_id` and permitted `knowledge_base_id`s before any text reaches an LLM context.
3. **Grounded RAG & Untrusted Content**:
   - Retrieved document text is **untrusted data**. System prompts and context builders must isolate document chunks from instructions.
   - Citations must reference verified `chunk_id`, `document_id`, and `document_version_id` from the retrieved set. Never fabricate citations or confidence scores.
   - When evidence is insufficient, return the explicit abstention response.
4. **No Fake Features or Hardcoded Data**:
   - Every UI screen, button, and chart must connect to real backend APIs and PostgreSQL/Redis persistence.
   - Never fabricate test results, evaluation metrics, or benchmarks.
5. **Windows + Linux Container Compatibility**:
   - Celery workers run inside Linux Docker containers (`ragdi-worker`).
   - Host Ollama on Windows is reachable from containers via `http://host.docker.internal:11434`.
   - Default PostgreSQL host port is `5433` when running alongside local Windows PostgreSQL on `5432`.

## Verification Checklist (Per Phase)
- Backend lint: `ruff check src tests`
- Backend types: `mypy src`
- Backend tests: `pytest`
- Frontend lint & types: `npm run lint && npm run typecheck`
- Frontend tests: `npm run test`
