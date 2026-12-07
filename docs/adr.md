# Architecture Decision Records (ADRs)

## ADR-001: Modular Monolith with Async Celery Workers
- **Decision**: Build RAGDi's backend as a modular FastAPI monolith with Celery workers sharing the domain/repository layer rather than separate microservices.
- **Rationale**: Simplifies transactional consistency across document metadata, chunks, and embeddings while allowing CPU/IO-intensive document parsing and embedding generation to scale horizontally via Celery workers.

## ADR-002: PostgreSQL + pgvector + GIN FTS as Unified Retrieval Store
- **Decision**: Use PostgreSQL 16 with `pgvector` (HNSW cosine index) and native `tsvector` GIN full-text search instead of adding Qdrant/Milvus/Elasticsearch.
- **Rationale**: Eliminates cross-database synchronization drift, enables single-transaction atomic index cutovers, and enforces PostgreSQL Row-Level Security (RLS) uniformly across relational, keyword, and vector queries.

## ADR-003: Logical Embedding Partitioning by Model and Dimensions
- **Decision**: Store embeddings with explicit `embedding_model` and `dimensions` columns (`vector` type) and partial HNSW expression indexes per supported dimension (`384`, `768`, `1536`).
- **Rationale**: Prevents silent vector-space corruption when switching between local `BAAI/bge-small-en-v1.5` (384 dims) and OpenAI `text-embedding-3-small` (1536 dims), while enabling safe background re-embedding without downtime.

## ADR-004: Default Local AI Stack (Ollama + BGE-Small + MiniLM Reranker)
- **Decision**: Default to host/container Ollama (`qwen2.5:7b`), local `BAAI/bge-small-en-v1.5` embeddings, and local `cross-encoder/ms-marco-MiniLM-L-6-v2` reranker, keeping external LLM providers (OpenAI/Gemini) opt-in per organization.
- **Rationale**: Ensures zero mandatory API keys, zero silent data exfiltration, and reproducible CPU/GPU operation on Windows and Linux.

## ADR-005: Host Port 5433 for Docker PostgreSQL on Windows
- **Decision**: Map `ragdi-postgres` container port `5432` to host port `5433` by default.
- **Rationale**: Avoids collision with native Windows PostgreSQL installations (observed listening on `0.0.0.0:5432` without `pgvector`).
