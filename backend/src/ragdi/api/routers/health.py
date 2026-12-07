"""Health, readiness, and system status endpoints."""

from __future__ import annotations

import inspect

import redis.asyncio as aioredis
from fastapi import APIRouter
from sqlalchemy import text

from ragdi.core.config import get_settings
from ragdi.core.database import get_async_session_factory
from ragdi.rag.providers.llm import resolve_llm_provider
from ragdi.storage.object_store import get_object_store

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def liveness() -> dict[str, str]:
    settings = get_settings()
    return {"status": "alive", "service": settings.app_name, "version": settings.app_version}


async def _collect_checks() -> dict[str, bool]:
    checks: dict[str, bool] = {"database": False, "redis": False, "storage": False}
    try:
        factory = get_async_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        checks["database"] = False

    try:
        client = aioredis.from_url(get_settings().redis_url)
        ping_res = client.ping()
        if inspect.isawaitable(ping_res):
            await ping_res
        await client.aclose()
        checks["redis"] = True
    except Exception:
        checks["redis"] = False

    try:
        checks["storage"] = get_object_store().health_check()
    except Exception:
        checks["storage"] = False
    return checks


@router.get("/ready")
async def readiness() -> dict[str, object]:
    checks = await _collect_checks()
    all_ok = all(checks.values())
    return {"status": "ready" if all_ok else "degraded", "checks": checks}


@router.get("/status")
async def system_status() -> dict[str, object]:
    checks = await _collect_checks()
    settings = get_settings()
    llm_ok = False
    try:
        llm = resolve_llm_provider()
        llm_ok = await llm.health_check()
    except Exception:
        llm_ok = False

    checks["llm_provider"] = llm_ok
    all_ok = checks["database"] and checks["redis"] and checks["storage"]
    return {
        "status": "ready" if all_ok else "degraded",
        "environment": settings.app_env,
        "version": settings.app_version,
        "llm_provider": settings.llm_provider,
        "llm_model": settings.ollama_model if settings.llm_provider == "ollama" else settings.llm_provider,
        "embedding_model": settings.embedding_model,
        "checks": checks,
    }
