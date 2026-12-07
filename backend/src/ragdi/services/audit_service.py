"""Audit logging service for immutable tenant security and activity events."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ragdi.models.governance import AuditLog


async def record_audit_event(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Persist an audit log record inside the current tenant transaction."""
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        status=status,
        details_json=details or {},
    )
    session.add(entry)
    await session.flush()
    return entry
