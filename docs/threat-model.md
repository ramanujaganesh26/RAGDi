# Security Threat Model (STRIDE + OWASP Web & LLM Top 10)

## Assets Protected
1. Tenant documents & extracted chunks (confidential enterprise knowledge).
2. User credentials, JWT signing secrets, refresh tokens, and encrypted AI provider API keys.
3. Audit logs, usage telemetry, and RBAC permission boundaries.

## Threat Matrix & Controls
| Threat | Vector | Mitigation in RAGDi |
|---|---|---|
| **Cross-Tenant Data Leakage (BOLA/IDOR)** | Manipulated `document_id`, `kb_id`, `conversation_id`, or vector search leakage | Explicit `organization_id` scoping in every repository query + PostgreSQL RLS (`NOBYPASSRLS`) + pre-retrieval KB authorization filter |
| **Prompt Injection (LLM01)** | Malicious instructions hidden inside uploaded PDF/DOCX/HTML | Untrusted `<document_context>` delimiters, strict system prompt boundary, zero tool/shell/SQL execution granted to answer LLM |
| **Sensitive Info Disclosure (LLM06)** | Silent transmission to OpenAI/Gemini or leaking system prompts/keys | External providers blocked unless `ALLOW_EXTERNAL_LLM_PROVIDERS=true` AND explicit org-admin opt-in; Fernet encryption at rest; secret redaction in logs |
| **Token Replay & Session Hijacking** | Stolen refresh token | Rotating hashed refresh tokens (`SHA-256`) in `HttpOnly` cookies; reuse detection revokes entire token family |
| **CSRF** | Cross-origin state-changing request with cookies | Double-submit `X-CSRF-Token` validation + `SameSite=Lax` + strict CORS allowlist |
| **Malicious File Upload / Zip Bomb** | Oversized PDF/DOCX/XLSX or path traversal filename | Magic-byte MIME verification, filename sanitization (`UUID` storage keys), `50 MB` limit, bounded archive decompression |
| **Brute Force / DoS** | High-rate login or LLM query flooding | Redis sliding-window rate limiting on `/auth/login` and API endpoints, request timeouts, bounded Celery retries |
