# RAGDi Security Policy & Threat Model Summary

## Security Architecture Principles
1. **Defense-in-Depth Multi-Tenancy**: Every tenant query filters by `organization_id` at the service/repository layer AND runs inside a PostgreSQL transaction with `SET LOCAL app.current_org_id = '<uuid>'` enforced by Row-Level Security policies on a `NOBYPASSRLS` application role (`ragdi_app`).
2. **Authentication**:
   - Passwords hashed with Argon2id (`argon2-cffi`).
   - Access tokens are short-lived JWTs (15 min default).
   - Refresh tokens are cryptographically random, stored only as SHA-256 hashes in PostgreSQL, delivered via `HttpOnly` cookies, rotated on every use, and protected by token-family reuse detection.
   - Mutating cookie-authenticated endpoints require CSRF validation.
   - Login and password recovery endpoints enforce Redis-backed sliding-window rate limits and account lockout thresholds.
3. **LLM & RAG Security (OWASP LLM Top 10)**:
   - **Prompt Injection**: Retrieved document chunks are wrapped in explicit untrusted-data delimiters; system instructions forbid following commands embedded in documents.
   - **Sensitive Data Disclosure**: External LLM providers (OpenAI, Gemini) are disabled by default (`ALLOW_EXTERNAL_LLM_PROVIDERS=false`) and require explicit organization admin opt-in. API keys are encrypted at rest with Fernet (`CREDENTIALS_ENCRYPTION_KEY`) and never returned in API responses or logs.
   - **Excessive Agency**: Answer-generation LLMs have zero tool access to shell, filesystem, network, or SQL.
4. **Document Ingestion Safety**:
   - Uploads enforce max file size (`50 MB` default), allowed extensions, magic-byte MIME verification, sanitized filenames (no path traversal), and archive/zip-bomb expansion limits (DOCX/PPTX/XLSX).
5. **HTTP & Transport**:
   - Strict CORS allowlist, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and Content Security Policy via Nginx/FastAPI middleware.

## Reporting Vulnerabilities
Report security issues privately to the project maintainers before public disclosure. Do not disclose unpatched vulnerabilities in public issue trackers.
