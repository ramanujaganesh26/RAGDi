# RAGDi Architecture

## Overview
RAGDi is a multi-tenant enterprise Document Intelligence platform implemented as a modular monolith with asynchronous background ingestion workers.

```mermaid
flowchart TB
    UI[RAGDi Web App\nReact + TypeScript + Vite] -->|HTTPS / REST / SSE| Proxy[Nginx Reverse Proxy]
    Proxy --> API[FastAPI Backend\nAuth / RBAC / RAG / REST / SSE]
    API --> Auth[Auth & Tenant Isolation\nArgon2id + JWT + RLS]
    API --> DocSvc[Document Service]
    API --> RAGEngine[RAG Engine\nHybrid + RRF + Rerank + Citation Validator]
    DocSvc --> Redis[(Redis\nBroker / Cache / Rate Limit)]
    Redis --> Worker[Celery Worker\nDocling / OCR / Chunking / Embeddings]
    API --> PG[(PostgreSQL 16 + pgvector\nRLS + HNSW + GIN FTS)]
    Worker --> PG
    DocSvc --> S3[(MinIO / S3 Object Storage)]
    Worker --> S3
    RAGEngine --> Providers[LLM Providers\nOllama / OpenAI / Gemini]
    API --> Obs[Observability\nOpenTelemetry + Prometheus + Grafana]
```

## Core Subsystems
1. **API & Transport Layer (`ragdi.api`)**: Versioned `/api/v1/` REST & SSE endpoints, request IDs, structured error handling, rate limiting, CSRF protection, and OpenAPI schema generation.
2. **Auth & Multi-Tenancy (`ragdi.auth`, `ragdi.security`)**: Argon2id password hashing, short-lived JWT access tokens, rotating hashed refresh tokens in HTTP-only cookies with reuse detection, organization memberships, 5-tier RBAC (`owner`, `admin`, `editor`, `member`, `viewer`), and PostgreSQL RLS defense-in-depth via `ragdi_app` (`NOBYPASSRLS`).
3. **Document Storage & Ingestion (`ragdi.storage`, `ragdi.ingestion`, `ragdi.workers`)**: S3-compatible private object storage (MinIO locally), SHA-256 deduplication, magic-byte & MIME validation, versioned documents, Docling + format-specific extractors (PDF, scanned PDF/OCR, DOCX, PPTX, XLSX, CSV, MD, TXT, HTML, PNG, JPEG), configurable chunking, and durable Celery ingestion jobs with atomic index cutover.
4. **Vector & Full-Text Index (`ragdi.rag.embeddings`, `ragdi.models`)**: `pgvector` embeddings partitioned logically by `(embedding_model, dimensions)` with partial HNSW cosine indexes and PostgreSQL `tsvector` GIN full-text search.
5. **Advanced RAG Engine (`ragdi.rag`)**:
   - Query normalization & optional query rewriting / decomposition
   - Permission-filtered dense vector + PostgreSQL FTS keyword retrieval (`40` + `40` candidates)
   - Reciprocal Rank Fusion (`k=60`, top `30`)
   - Cross-encoder reranking (`top 8`)
   - Parent-child context expansion, deduplication & token budgeting
   - Untrusted-data prompt framing & streaming generation
   - Deterministic citation validation & abstention detection
6. **Observability (`ragdi.observability`)**: Structured JSON logging with correlation IDs and secret redaction, Prometheus metrics (`/metrics`), OpenTelemetry spans, and Grafana dashboards.

## Environment & Port Allocation (Windows + Docker)
- Inspected Windows host already runs local PostgreSQL 18 on `5432` and Ollama on `127.0.0.1:11434`.
- Docker Compose maps `ragdi-postgres` (`pgvector/pgvector:pg16`) to host `5433:5432`, `ragdi-redis` to `6379`, `ragdi-storage` (MinIO) to `9000/9001`, `ragdi-backend` to `8000`, `ragdi-frontend` to `5173`, `ragdi-proxy` to `8080`, and `ragdi-mailpit` to `1025/8025`.
