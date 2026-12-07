"""FastAPI application entrypoint, middleware, exception handlers, and router mounting."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from ragdi.api.routers import (
    auth,
    conversations,
    documents,
    governance,
    health,
    knowledge_bases,
    organizations,
    search,
)
from ragdi.core.config import get_settings
from ragdi.core.database import dispose_engines
from ragdi.core.exceptions import RAGDiError
from ragdi.core.security_headers import RequestContextAndSecurityMiddleware
from ragdi.observability.logging import configure_logging, get_logger
from ragdi.observability.metrics import (
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS_TOTAL,
    render_prometheus_metrics,
)

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    logger.info("ragdi_api_starting", env=settings.app_env, version=settings.app_version)
    yield
    await dispose_engines()
    logger.info("ragdi_api_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="RAGDi — RAG Document Intelligence API",
        version=settings.app_version,
        description="Enterprise multi-tenant RAG Document Intelligence platform API.",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Organization-ID", "X-Request-ID"],
    )
    app.add_middleware(RequestContextAndSecurityMiddleware)

    @app.middleware("http")
    async def prometheus_middleware(request: Request, call_next: object) -> Response:
        start = time.perf_counter()
        response: Response = await call_next(request)  # type: ignore[operator]
        if settings.prometheus_enabled and not request.url.path.startswith("/metrics"):
            duration = time.perf_counter() - start
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method,
                path=request.url.path,
                status=str(response.status_code),
            ).inc()
            HTTP_REQUEST_DURATION.labels(
                method=request.method,
                path=request.url.path,
            ).observe(duration)
        return response

    @app.exception_handler(RAGDiError)
    async def ragdi_error_handler(request: Request, exc: RAGDiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.error_code,
                    "message": exc.message,
                    "details": exc.details,
                    "request_id": request.headers.get("X-Request-ID"),
                }
            },
        )

    if settings.otel_enabled:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app)
        except Exception as exc:
            logger.warning("otel_instrumentation_skipped", error=str(exc))

    api_prefix = "/api/v1"
    app.include_router(health.router, prefix=api_prefix)
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(organizations.router, prefix=api_prefix)
    app.include_router(governance.router, prefix=api_prefix)
    app.include_router(knowledge_bases.router, prefix=api_prefix)
    app.include_router(documents.router, prefix=api_prefix)
    app.include_router(search.router, prefix=api_prefix)
    app.include_router(conversations.router, prefix=api_prefix)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> Response:
        payload, content_type = render_prometheus_metrics()
        return Response(content=payload, media_type=content_type)

    return app


app = create_app()
