# System Architecture & Performance Notes

See [ARCHITECTURE.md](../ARCHITECTURE.md) for the primary system diagram.

## Request Lifecycle & Tracing
```mermaid
sequenceDiagram
    participant C as Client (React)
    participant A as FastAPI API
    participant P as PostgreSQL + pgvector
    participant R as Reranker
    participant L as LLM Provider

    C->>A: POST /api/v1/conversations/{id}/messages/stream
    A->>A: Verify JWT + Org Membership + KB RBAC
    A->>P: SET LOCAL app.current_org_id
    par Hybrid Retrieval
        A->>P: Vector cosine top-40 (filtered by org + KBs)
        A->>P: FTS tsvector top-40 (filtered by org + KBs)
    end
    A->>A: Reciprocal Rank Fusion (top-30)
    A->>R: Cross-encoder rerank (top-8)
    A->>A: Deduplicate + Expand Parents + Token Budget
    A->>L: Stream completion with untrusted context delimiters
    L-->>C: SSE provisional delta tokens
    A->>A: Validate citations against retrieved chunk IDs
    A->>P: Persist message, citations & usage record
    A-->>C: SSE final validated payload
```

## Hardware & Benchmark Notes
- Host inspected: Intel Core Ultra 7 255H (16 logical cores), 23.4 GB RAM, NVIDIA RTX 5050 Laptop GPU (8 GB VRAM).
- Default CPU-compatible models (`BAAI/bge-small-en-v1.5`, `ms-marco-MiniLM-L-6-v2`) keep memory footprint under ~600 MB per worker process while delivering sub-50ms query embedding/reranking latency on small/medium batches.
