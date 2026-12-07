# RAGDi REST API Reference

Base URL: `/api/v1`

OpenAPI interactive documentation is served at `/docs` and `/redoc` (with OpenAPI JSON at `/openapi.json`) when running the FastAPI server.

## Resource Groups
- `/api/v1/auth` — Registration, login, email verification, password recovery/reset, token refresh (HTTP-only cookie + CSRF), logout, logout-all.
- `/api/v1/users` — Current profile, password update.
- `/api/v1/organizations` — Create/list/update organizations, switch active context.
- `/api/v1/memberships` — Team members, invitations, accept invite, role updates, removal.
- `/api/v1/knowledge-bases` — CRUD, explicit KB permission overrides.
- `/api/v1/collections` — Folder/collection hierarchy inside knowledge bases.
- `/api/v1/documents` — Multipart bulk upload, list/filter, details, download/preview stream, rename, tags, reprocess, cancel, delete, chunk inspector (admin).
- `/api/v1/document-versions` — Version history and comparison metadata.
- `/api/v1/ingestion-jobs` — Queue & job monitoring, retry, cancel.
- `/api/v1/search` — Natural language semantic, keyword, and hybrid search + admin retrieval diagnostics.
- `/api/v1/conversations` & `/api/v1/messages` — Conversation CRUD, export, SSE streaming query (`POST /conversations/{id}/messages/stream`), cancellation, regeneration.
- `/api/v1/citations` — Verified citation inspection & source snippet resolution.
- `/api/v1/feedback` — Helpful / unhelpful message feedback.
- `/api/v1/providers` — Encrypted per-org LLM/embedding provider configuration & health checks.
- `/api/v1/analytics` — Real DB-aggregated usage, latency, ingestion, feedback, and exportable CSV/JSON reports.
- `/api/v1/audit-logs` — Filterable immutable security/activity log.
- `/api/v1/evaluations` — Evaluation datasets & benchmark run results.
- `/api/v1/health` — Liveness (`/live`), readiness (`/ready`), detailed system health (`/status`).
