# Troubleshooting & Operational Runbooks

## Common Issues

### 1. Port 5432 Conflict on Windows
- **Symptom**: Docker fails to bind `0.0.0.0:5432`.
- **Cause**: Native Windows PostgreSQL service (`postgresql-x64-18`) listens on `5432`.
- **Resolution**: Keep `POSTGRES_PORT=5433` in `.env` so `ragdi-postgres` binds `5433:5432`.

### 2. Ollama Unreachable from Docker Containers
- **Symptom**: `ragdi-backend` logs connection refused to `http://localhost:11434`.
- **Cause**: Inside a container, `localhost` refers to the container itself.
- **Resolution**: Set `OLLAMA_BASE_URL=http://host.docker.internal:11434` for containerized backend/worker services.

### 3. Document Stuck in `Extracting` / `Queued`
- **Runbook**:
  1. Check worker health: `docker compose logs -f ragdi-worker`.
  2. Check Redis queue depth via `/api/v1/health/ready` or `docker compose exec ragdi-redis redis-cli LLEN celery`.
  3. Trigger retry via UI ("Reprocess") or `POST /api/v1/documents/{id}/reprocess`.

### 4. Database Migration Recovery
- **Runbook**:
  1. Never run migrations using `ragdi_app`; use `DATABASE_ADMIN_URL` (`ragdi_admin`).
  2. Inspect status: `uv run alembic current`.
  3. Apply migrations: `uv run alembic upgrade head`.
  4. Backup before destructive schema updates: `pg_dump -Fc -h localhost -p 5433 -U ragdi_admin ragdi > backup.dump`.
