# Contributing to RAGDi

## Development Workflow
1. Copy `.env.example` to `.env` and run `python scripts/init_env.py` to generate development secrets.
2. Start infrastructure services: `docker compose up -d ragdi-postgres ragdi-redis ragdi-storage ragdi-mailpit`.
3. Backend setup:
   ```powershell
   cd backend
   uv sync --all-extras
   uv run alembic upgrade head
   uv run pytest
   ```
4. Frontend setup:
   ```powershell
   cd frontend
   npm ci
   npm run dev
   ```

## Code Standards
- Backend: Python 3.12+, strict `mypy`, `ruff` lint/format, `pytest` (>= 85% coverage target).
- Frontend: TypeScript strict mode, ESLint, Vitest + React Testing Library, Playwright E2E.
- Keep architectural boundaries clean and verify every change with automated tests.
