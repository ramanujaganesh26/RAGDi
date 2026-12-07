# Local Development Guide (Windows & Linux)

## Prerequisites
- Python 3.12+ and `uv`
- Node.js 20+ (verified with Node v26.13.1) and `npm`
- Docker Desktop (WSL 2 backend on Windows)
- Ollama (`http://localhost:11434`) with a local instruction model (e.g., `ollama pull qwen2.5:7b`)

## 1. Environment Initialization
```powershell
python scripts/init_env.py
```
This creates `.env` from `.env.example` with cryptographically generated `JWT_SECRET`, `CSRF_SECRET`, `CREDENTIALS_ENCRYPTION_KEY`, and local service passwords.

## 2. Start Backing Infrastructure
```powershell
docker compose up -d ragdi-postgres ragdi-redis ragdi-storage ragdi-mailpit
```
Note: `ragdi-postgres` binds to host port `5434` (`POSTGRES_PORT=5434`) to avoid colliding with native PostgreSQL (`5432`) or existing container stacks (`5433`).

## 3. Run Database Migrations & Optional Demo Seed
```powershell
cd backend
uv sync --all-extras
uv run alembic upgrade head
# Optional demo seed (Acme Corporation):
python ../scripts/seed_demo.py
```

## 4. Start API, Worker & Frontend
- **Backend API (Windows host)**:
  ```powershell
  cd backend
  uv run uvicorn ragdi.main:app --reload --host 0.0.0.0 --port 8000
  ```
- **Celery Worker (Linux container — recommended on Windows)**:
  ```powershell
  docker compose up -d ragdi-worker
  ```
- **Frontend (Vite Dev Server)**:
  ```powershell
  cd frontend
  npm ci
  npm run dev
  ```

## URLs
- Frontend UI: http://localhost:5173
- Backend API / OpenAPI: http://localhost:8000/docs
- SeaweedFS Master / S3 API: http://localhost:9333 / http://localhost:9000
- Mailpit Inbox (Verification / Reset emails): http://localhost:8026
