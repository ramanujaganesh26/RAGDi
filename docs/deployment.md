# Production & Cloud Deployment Guide

## Containerized Stack (`docker compose up --build`)
The production-oriented `docker-compose.yml` provisions:
- `ragdi-proxy` (Nginx reverse proxy with TLS-ready config, CSP, security headers, SSE proxy buffering disabled)
- `ragdi-frontend` (Non-root Nginx serving built Vite static bundle)
- `ragdi-backend` (Multi-stage non-root FastAPI + Uvicorn)
- `ragdi-worker` (Multi-stage non-root Celery worker with resource limits & graceful shutdown)
- `ragdi-postgres` (`pgvector/pgvector:pg16` with `ragdi_app` `NOBYPASSRLS` role)
- `ragdi-redis` (Persistent AOF queue/cache)
- `ragdi-storage` (MinIO S3-compatible object storage)

Optional observability/local-LLM profiles:
- `--profile monitoring` starts `ragdi-prometheus` and `ragdi-grafana`
- `--profile local-llm` starts `ragdi-ollama` inside Docker (omit when using host Ollama on Windows)

## AWS Reference Architecture
See `infrastructure/terraform/` for Terraform templates modeling:
- **Compute**: Amazon ECS Fargate (`ragdi-api`, `ragdi-worker`, `ragdi-frontend`) behind an Application Load Balancer with ACM TLS certificates.
- **Database**: Amazon RDS for PostgreSQL 16 with `pgvector`, Multi-AZ, automated snapshots (35-day retention), KMS encryption, and IAM/Secrets Manager rotation.
- **Cache/Queue**: Amazon ElastiCache for Redis (TLS in-transit, AUTH token).
- **Storage**: Private Amazon S3 bucket with SSE-KMS, versioning, public access blocked, and lifecycle rules.
- **Observability**: AWS CloudWatch Logs/Alarms + OpenTelemetry collector.

### Estimated Sizing & Cost Considerations
- Baseline Dev/Staging (~10-25 active users): `2 vCPU / 4 GB` API + `4 vCPU / 8 GB` Worker (CPU embeddings) + `db.t4g.medium` RDS + `cache.t4g.micro` Redis (~USD 180-300/month before external LLM API token spend).
- Production HA: Scale workers horizontally on queue depth; consider GPU-backed inference or managed OpenAI/Gemini endpoints for high-concurrency LLM generation.
