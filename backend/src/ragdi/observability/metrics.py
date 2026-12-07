"""Prometheus metrics and OpenTelemetry setup."""

from __future__ import annotations

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS_TOTAL = Counter(
    "ragdi_http_requests_total",
    "Total HTTP requests handled by RAGDi API",
    ["method", "path", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "ragdi_http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path"],
)

RAG_QUERIES_TOTAL = Counter(
    "ragdi_rag_queries_total",
    "Total RAG queries executed",
    ["provider", "evidence_status"],
)

RAG_RETRIEVAL_DURATION = Histogram(
    "ragdi_retrieval_duration_seconds",
    "Hybrid retrieval duration in seconds",
)

INGESTION_JOBS_TOTAL = Counter(
    "ragdi_ingestion_jobs_total",
    "Document ingestion job outcomes",
    ["status"],
)


def render_prometheus_metrics() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
