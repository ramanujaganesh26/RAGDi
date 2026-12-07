# RAGDi — RAG Document Intelligence

> **From Documents to Intelligence.**

RAGDi is an enterprise-grade, multi-tenant Retrieval-Augmented Generation (RAG) and Document Intelligence platform. Organizations upload complex documents into isolated knowledge bases, search across formats using hybrid vector + full-text retrieval with cross-encoder reranking, and receive streaming, citation-verified AI answers backed by original source previews.

## Key Capabilities
- **Multi-Tenant Security & RBAC**: Isolated organizations with 5-tier RBAC (`owner`, `admin`, `editor`, `member`, `viewer`), PostgreSQL Row-Level Security (`NOBYPASSRLS`), Argon2id auth, rotating refresh tokens with reuse detection, CSRF protection, and audit logging.
- **Intelligent Document Ingestion**: Asynchronous Celery pipeline supporting PDF, scanned PDF (OCR), DOCX, PPTX, XLSX, CSV, Markdown, TXT, HTML, PNG, and JPEG stored privately in S3/MinIO with SHA-256 deduplication and versioning.
- **Hybrid RAG & Reranking**: Configurable chunking (`heading_aware`, `recursive`, `fixed`, `parent_child`, `table_aware`), `pgvector` dense retrieval + PostgreSQL `tsvector` keyword search, Reciprocal Rank Fusion, Cross-Encoder reranking, and deterministic citation validation.
- **Provider-Agnostic AI**: Local Ollama (`qwen2.5:7b` / `llama3.1:8b`), local `BAAI/bge-small-en-v1.5` embeddings, plus optional OpenAI and Google Gemini adapters with encrypted per-org credentials.
- **Enterprise Web Workspace**: Linear/Notion-inspired React + TypeScript interface with 3-panel AI Assistant + PDF.js/structured Source Inspector, Intelligent Search, Analytics, Team/RBAC Admin, System Health, and Evaluation Dashboard.

## Tech Stack & Languages

| Layer | Languages & Technologies |
| :--- | :--- |
| **Backend & RAG Engine** | Python 3.12 (`FastAPI`, `SQLAlchemy 2.x`, `Alembic`, `Celery`, `Pydantic v2`, `httpx`) |
| **Frontend Workspace** | TypeScript, React 19, Vite, Tailwind CSS, TanStack Query, PDF.js, Recharts |
| **Data, Vector & Security** | PostgreSQL 16 + `pgvector`, PL/pgSQL (`FORCE ROW LEVEL SECURITY`), Redis, SeaweedFS / S3 |
| **Local AI & Models** | Ollama (`qwen2.5:7b` / `llama3.1:8b`), `BAAI/bge-small-en-v1.5`, Cross-Encoder Reranking |
| **Infrastructure & DevOps** | Docker, Shell, Terraform (HCL), Nginx, Prometheus, Grafana, GitHub Actions CI |

## Live Demo Video & Walkthrough

![RAGDi Live Demo Highlights](demo-media/videos/ragdi-demo-highlights.gif)

- **Full HD Walkthrough Video (46s, 1440×900 WebM)**: [demo-media/videos/ragdi-live-demo.webm](demo-media/videos/ragdi-live-demo.webm)
- **Live Stack Tested**: Local Ollama (`qwen2.5:7b`), PostgreSQL 16 + `pgvector` + Row-Level Security (`ragdi_app`), Redis + Celery Worker, SeaweedFS S3 storage, FastAPI, and React/Vite frontend.

## Photo Clips Gallery

| Workspace Overview | Intelligent Hybrid Search |
| :---: | :---: |
| ![Overview](demo-media/photos/03-dashboard-overview.png) | ![Hybrid Search](demo-media/photos/07-hybrid-search.png) |

| Grounded AI Assistant & Citation Inspector | Live Ollama (`qwen2.5:7b`) Streaming & Abstention |
| :---: | :---: |
| ![Citation Inspector](demo-media/photos/09-source-inspector-citation.png) | ![Live Ollama Reply](demo-media/photos/10-assistant-live-ollama-reply.png) |

| Multi-Format Document Library | Analytics Telemetry & Token Metrics |
| :---: | :---: |
| ![Documents](demo-media/photos/05-documents-library.png) | ![Analytics](demo-media/photos/11-analytics-telemetry.png) |

| Local AI Model Configuration | System Health & Dependency Probes |
| :---: | :---: |
| ![AI Models](demo-media/photos/13-ai-models-ollama.png) | ![System Health](demo-media/photos/14-system-health.png) |

<details>
<summary>All 14 Demo Screenshots (Landing, Login, Knowledge Bases, Details, Assistant, Evaluations)</summary>

- [01-landing.png](demo-media/photos/01-landing.png) — Public landing page
- [02-login-ram.png](demo-media/photos/02-login-ram.png) — Sign-in flow
- [03-dashboard-overview.png](demo-media/photos/03-dashboard-overview.png) — Organization overview
- [04-knowledge-bases.png](demo-media/photos/04-knowledge-bases.png) — Knowledge base management
- [05-documents-library.png](demo-media/photos/05-documents-library.png) — Indexed multi-format document library
- [06-document-details.png](demo-media/photos/06-document-details.png) — Document version & metadata inspector
- [07-hybrid-search.png](demo-media/photos/07-hybrid-search.png) — Hybrid vector + keyword RRF search with highlights
- [08-assistant-conversation.png](demo-media/photos/08-assistant-conversation.png) — Grounded Q&A thread
- [09-source-inspector-citation.png](demo-media/photos/09-source-inspector-citation.png) — Interactive source chunk inspector
- [10-assistant-live-ollama-reply.png](demo-media/photos/10-assistant-live-ollama-reply.png) — Live Ollama streaming reply + explicit abstention
- [11-analytics-telemetry.png](demo-media/photos/11-analytics-telemetry.png) — Usage, latency, and token analytics
- [12-evaluations-benchmarks.png](demo-media/photos/12-evaluations-benchmarks.png) — RAG evaluation dashboard
- [13-ai-models-ollama.png](demo-media/photos/13-ai-models-ollama.png) — Local Ollama model selector
- [14-system-health.png](demo-media/photos/14-system-health.png) — Live dependency health probes

</details>

## Quick Start (Docker Compose)
```powershell
python scripts/init_env.py
docker compose up --build
```
See [docs/local-development.md](docs/local-development.md) and [docs/deployment.md](docs/deployment.md) for full details.
