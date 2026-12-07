"""Providers, real database analytics, audit logs, and evaluation endpoints."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import Integer, cast, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.auth.dependencies import TenantContext, require_permission
from ragdi.auth.rbac import Permission
from ragdi.core.config import get_settings
from ragdi.core.database import get_db_session
from ragdi.core.exceptions import NotFoundError
from ragdi.models.auth import Membership
from ragdi.models.conversation import Feedback
from ragdi.models.governance import AuditLog, EvaluationDataset, EvaluationRun, ProviderConfig, UsageRecord
from ragdi.models.knowledge import Document, DocumentStatusEnum, IngestionJob, KnowledgeBase
from ragdi.rag.providers.llm import OllamaLLMProvider, resolve_llm_provider
from ragdi.schemas.api import (
    AuditLogResponse,
    EvaluationRunRequest,
    ProviderConfigResponse,
    ProviderConfigUpsert,
)
from ragdi.security.tokens import decrypt_secret, encrypt_secret
from ragdi.services.audit_service import record_audit_event

router = APIRouter(tags=["governance"])


@router.get("/providers/ollama/models")
async def list_local_ollama_models(
    _ctx: TenantContext = Depends(require_permission(Permission.CHAT_QUERY)),
) -> dict[str, object]:
    settings = get_settings()
    provider = OllamaLLMProvider(base_url=settings.ollama_base_url, model=settings.ollama_model)
    models = await provider.list_models()
    return {
        "base_url": settings.ollama_base_url,
        "default_model": settings.ollama_model,
        "healthy": len(models) > 0 or await provider.health_check(),
        "models": models,
    }


@router.get("/providers", response_model=list[ProviderConfigResponse])
async def list_providers(
    ctx: TenantContext = Depends(require_permission(Permission.PROVIDERS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[ProviderConfigResponse]:
    rows = (
        await session.scalars(
            select(ProviderConfig)
            .where(ProviderConfig.organization_id == ctx.organization.id)
            .order_by(ProviderConfig.provider_type.asc(), ProviderConfig.provider_name.asc())
        )
    ).all()
    return [
        ProviderConfigResponse(
            id=p.id,
            provider_type=p.provider_type,
            provider_name=p.provider_name,
            model_name=p.model_name,
            base_url=p.base_url,
            has_api_key=bool(p.encrypted_api_key),
            is_enabled=p.is_enabled,
            is_default=p.is_default,
            external_processing_approved=p.external_processing_approved,
            updated_at=p.updated_at,
        )
        for p in rows
    ]


@router.put("/providers", response_model=ProviderConfigResponse)
async def upsert_provider(
    payload: ProviderConfigUpsert,
    ctx: TenantContext = Depends(require_permission(Permission.PROVIDERS_MANAGE)),
    session: AsyncSession = Depends(get_db_session),
) -> ProviderConfigResponse:
    if payload.is_default:
        await session.execute(
            update(ProviderConfig)
            .where(
                ProviderConfig.organization_id == ctx.organization.id,
                ProviderConfig.provider_type == payload.provider_type,
            )
            .values(is_default=False)
        )

    cfg = await session.scalar(
        select(ProviderConfig).where(
            ProviderConfig.organization_id == ctx.organization.id,
            ProviderConfig.provider_type == payload.provider_type,
            ProviderConfig.provider_name == payload.provider_name,
        )
    )
    if cfg is None:
        cfg = ProviderConfig(
            organization_id=ctx.organization.id,
            provider_type=payload.provider_type,
            provider_name=payload.provider_name,
            model_name=payload.model_name,
            base_url=payload.base_url,
            encrypted_api_key=encrypt_secret(payload.api_key) if payload.api_key else None,
            is_enabled=payload.is_enabled,
            is_default=payload.is_default,
            external_processing_approved=payload.external_processing_approved,
        )
        session.add(cfg)
    else:
        cfg.model_name = payload.model_name
        cfg.base_url = payload.base_url
        if payload.api_key:
            cfg.encrypted_api_key = encrypt_secret(payload.api_key)
        cfg.is_enabled = payload.is_enabled
        cfg.is_default = payload.is_default
        cfg.external_processing_approved = payload.external_processing_approved
    await session.flush()

    await record_audit_event(
        session,
        organization_id=ctx.organization.id,
        actor_user_id=ctx.user.id,
        action="provider.configured",
        resource_type="provider_config",
        resource_id=str(cfg.id),
        ip_address=ctx.ip_address,
        details={
            "provider_name": cfg.provider_name,
            "model_name": cfg.model_name,
            "external_processing_approved": cfg.external_processing_approved,
        },
    )
    await session.flush()
    await session.refresh(cfg)
    resp = ProviderConfigResponse(
        id=cfg.id,
        provider_type=cfg.provider_type,
        provider_name=cfg.provider_name,
        model_name=cfg.model_name,
        base_url=cfg.base_url,
        has_api_key=bool(cfg.encrypted_api_key),
        is_enabled=cfg.is_enabled,
        is_default=cfg.is_default,
        external_processing_approved=cfg.external_processing_approved,
        updated_at=cfg.updated_at,
    )
    await session.commit()
    return resp


@router.post("/providers/{provider_id}/health")
async def check_provider_health(
    provider_id: uuid.UUID,
    ctx: TenantContext = Depends(require_permission(Permission.PROVIDERS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    cfg = await session.scalar(
        select(ProviderConfig).where(
            ProviderConfig.id == provider_id,
            ProviderConfig.organization_id == ctx.organization.id,
        )
    )
    if cfg is None:
        raise NotFoundError("Provider config not found")
    key = decrypt_secret(cfg.encrypted_api_key) if cfg.encrypted_api_key else None
    try:
        provider = resolve_llm_provider(
            provider_name=cfg.provider_name,
            model_name=cfg.model_name,
            api_key=key,
            base_url=cfg.base_url,
            org_external_approved=cfg.external_processing_approved,
        )
        healthy = await provider.health_check()
        return {"healthy": healthy, "provider": cfg.provider_name, "model": cfg.model_name}
    except Exception as exc:
        return {"healthy": False, "provider": cfg.provider_name, "error": str(exc)}


@router.get("/analytics/summary")
async def get_analytics_summary(
    days: int = Query(default=30, ge=1, le=365),
    knowledge_base_id: uuid.UUID | None = Query(default=None),
    ctx: TenantContext = Depends(require_permission(Permission.ANALYTICS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    org_id = ctx.organization.id
    since = datetime.now(UTC) - timedelta(days=days)

    doc_stmt = select(func.count(Document.id)).where(Document.organization_id == org_id, Document.deleted_at.is_(None))
    indexed_stmt = select(func.count(Document.id)).where(
        Document.organization_id == org_id,
        Document.deleted_at.is_(None),
        Document.status == DocumentStatusEnum.READY,
    )
    if knowledge_base_id:
        doc_stmt = doc_stmt.where(Document.knowledge_base_id == knowledge_base_id)
        indexed_stmt = indexed_stmt.where(Document.knowledge_base_id == knowledge_base_id)

    total_documents = int((await session.scalar(doc_stmt)) or 0)
    indexed_documents = int((await session.scalar(indexed_stmt)) or 0)
    total_kbs = int(
        (await session.scalar(select(func.count(KnowledgeBase.id)).where(KnowledgeBase.organization_id == org_id))) or 0
    )
    active_users = int(
        (
            await session.scalar(
                select(func.count(Membership.id)).where(
                    Membership.organization_id == org_id, Membership.is_active.is_(True)
                )
            )
        )
        or 0
    )

    jobs_total = int(
        (await session.scalar(select(func.count(IngestionJob.id)).where(IngestionJob.organization_id == org_id))) or 0
    )
    jobs_ready = int(
        (
            await session.scalar(
                select(func.count(IngestionJob.id)).where(
                    IngestionJob.organization_id == org_id,
                    IngestionJob.status == DocumentStatusEnum.READY,
                )
            )
        )
        or 0
    )
    jobs_failed = int(
        (
            await session.scalar(
                select(func.count(IngestionJob.id)).where(
                    IngestionJob.organization_id == org_id,
                    IngestionJob.status == DocumentStatusEnum.FAILED,
                )
            )
        )
        or 0
    )
    ingestion_success_rate = round((jobs_ready / jobs_total) * 100, 1) if jobs_total > 0 else 100.0

    usage_filter = [
        UsageRecord.organization_id == org_id,
        UsageRecord.created_at >= since,
        UsageRecord.operation == "rag_query",
    ]
    if knowledge_base_id:
        usage_filter.append(UsageRecord.knowledge_base_id == knowledge_base_id)

    agg = (
        await session.execute(
            select(
                func.count(UsageRecord.id),
                func.coalesce(func.avg(UsageRecord.retrieval_latency_ms), 0),
                func.coalesce(func.avg(UsageRecord.total_latency_ms), 0),
                func.coalesce(func.sum(UsageRecord.prompt_tokens), 0),
                func.coalesce(func.sum(UsageRecord.completion_tokens), 0),
                func.coalesce(func.sum(UsageRecord.estimated_cost_usd), 0.0),
                func.coalesce(func.sum(cast(UsageRecord.citation_validation_failed, Integer)), 0),
            ).where(*usage_filter)
        )
    ).one()

    total_questions = int(agg[0] or 0)
    avg_retrieval_ms = round(float(agg[1] or 0), 1)
    avg_total_ms = round(float(agg[2] or 0), 1)
    prompt_tokens = int(agg[3] or 0)
    completion_tokens = int(agg[4] or 0)
    estimated_cost = round(float(agg[5] or 0.0), 4)
    citation_failures = int(agg[6] or 0)

    unanswerable_count = int(
        (
            await session.scalar(
                select(func.count(UsageRecord.id)).where(*usage_filter, UsageRecord.evidence_status == "insufficient")
            )
        )
        or 0
    )
    unanswerable_rate = round((unanswerable_count / total_questions) * 100, 1) if total_questions else 0.0

    helpful_count = int(
        (
            await session.scalar(
                select(func.count(Feedback.id)).where(Feedback.organization_id == org_id, Feedback.rating == "helpful")
            )
        )
        or 0
    )
    unhelpful_count = int(
        (
            await session.scalar(
                select(func.count(Feedback.id)).where(
                    Feedback.organization_id == org_id, Feedback.rating == "unhelpful"
                )
            )
        )
        or 0
    )

    daily_rows = (
        await session.execute(
            select(
                func.date_trunc("day", UsageRecord.created_at).label("day"),
                func.count(UsageRecord.id).label("questions"),
                func.coalesce(func.sum(UsageRecord.prompt_tokens + UsageRecord.completion_tokens), 0).label("tokens"),
            )
            .where(*usage_filter)
            .group_by("day")
            .order_by("day")
        )
    ).all()
    daily_usage = [
        {
            "date": row[0].date().isoformat(),
            "questions": int(row[1]),
            "tokens": int(row[2]),
        }
        for row in daily_rows
    ]

    model_rows = (
        await session.execute(
            select(
                UsageRecord.provider_name,
                UsageRecord.model_name,
                func.count(UsageRecord.id),
                func.coalesce(func.avg(UsageRecord.total_latency_ms), 0),
            )
            .where(*usage_filter)
            .group_by(UsageRecord.provider_name, UsageRecord.model_name)
        )
    ).all()

    return {
        "total_documents": total_documents,
        "indexed_documents": indexed_documents,
        "total_knowledge_bases": total_kbs,
        "active_users": active_users,
        "total_questions": total_questions,
        "ingestion_success_rate": ingestion_success_rate,
        "failed_ingestion_jobs": jobs_failed,
        "avg_retrieval_latency_ms": avg_retrieval_ms,
        "avg_response_duration_ms": avg_total_ms,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "estimated_cost_usd": estimated_cost,
        "unanswerable_rate_percent": unanswerable_rate,
        "citation_validation_failures": citation_failures,
        "feedback": {"helpful": helpful_count, "unhelpful": unhelpful_count},
        "daily_usage": daily_usage,
        "by_model": [
            {
                "provider": r[0],
                "model": r[1],
                "questions": int(r[2]),
                "avg_latency_ms": round(float(r[3]), 1),
            }
            for r in model_rows
        ],
    }


@router.get("/analytics/export")
async def export_analytics(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    days: int = Query(default=30, ge=1, le=365),
    ctx: TenantContext = Depends(require_permission(Permission.ANALYTICS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    summary = await get_analytics_summary(days=days, knowledge_base_id=None, ctx=ctx, session=session)
    if format == "json":
        return Response(
            content=json.dumps(summary, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="ragdi-analytics.json"'},
        )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["metric", "value"])
    for k, v in summary.items():
        if not isinstance(v, (list, dict)):
            writer.writerow([k, v])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="ragdi-analytics.csv"'},
    )


@router.get("/audit-logs", response_model=list[AuditLogResponse])
async def list_audit_logs(
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    ctx: TenantContext = Depends(require_permission(Permission.AUDIT_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[AuditLogResponse]:
    stmt = select(AuditLog).where(AuditLog.organization_id == ctx.organization.id)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    rows = (await session.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(limit))).all()
    return [AuditLogResponse.model_validate(a) for a in rows]


@router.get("/evaluations/datasets")
async def list_eval_datasets(
    ctx: TenantContext = Depends(require_permission(Permission.EVALUATIONS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, object]]:
    rows = (
        await session.scalars(
            select(EvaluationDataset)
            .where(EvaluationDataset.organization_id == ctx.organization.id)
            .order_by(EvaluationDataset.created_at.desc())
        )
    ).all()
    return [
        {
            "id": str(d.id),
            "name": d.name,
            "split": d.split,
            "description": d.description,
            "question_count": d.question_count,
            "provenance": d.provenance,
            "created_at": d.created_at.isoformat(),
        }
        for d in rows
    ]


@router.get("/evaluations/runs")
async def list_eval_runs(
    ctx: TenantContext = Depends(require_permission(Permission.EVALUATIONS_READ)),
    session: AsyncSession = Depends(get_db_session),
) -> list[dict[str, object]]:
    rows = (
        await session.scalars(
            select(EvaluationRun)
            .where(EvaluationRun.organization_id == ctx.organization.id)
            .order_by(EvaluationRun.created_at.desc())
            .limit(50)
        )
    ).all()
    return [
        {
            "id": str(r.id),
            "dataset_id": str(r.dataset_id),
            "configuration_name": r.configuration_name,
            "status": r.status,
            "metrics": r.metrics_json,
            "completed_at": r.completed_at.isoformat() if r.completed_at else None,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/evaluations/run", status_code=201)
async def execute_evaluation_run(
    payload: EvaluationRunRequest,
    ctx: TenantContext = Depends(require_permission(Permission.EVALUATIONS_RUN)),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, object]:
    from ragdi.rag.evaluation.runner import run_dataset_evaluation

    dataset = await session.scalar(
        select(EvaluationDataset).where(
            EvaluationDataset.id == payload.dataset_id,
            EvaluationDataset.organization_id == ctx.organization.id,
        )
    )
    if dataset is None:
        raise NotFoundError("Evaluation dataset not found")

    run = await run_dataset_evaluation(
        session,
        organization_id=ctx.organization.id,
        dataset=dataset,
        configuration_name=payload.configuration_name,
        retrieval_mode=payload.retrieval_mode,
        use_reranker=payload.use_reranker,
        enable_adaptive=payload.enable_adaptive,
    )
    await session.commit()
    return {
        "id": str(run.id),
        "configuration_name": run.configuration_name,
        "status": run.status,
        "metrics": run.metrics_json,
    }
