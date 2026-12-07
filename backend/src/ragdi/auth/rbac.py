"""Enterprise 5-role RBAC permission matrix and authorization helpers."""

from __future__ import annotations

from enum import StrEnum

from ragdi.models.auth import RoleEnum


class Permission(StrEnum):
    ORG_READ = "org:read"
    ORG_UPDATE = "org:update"
    ORG_DELETE = "org:delete"
    MEMBERS_READ = "members:read"
    MEMBERS_MANAGE = "members:manage"
    KB_READ = "kb:read"
    KB_CREATE = "kb:create"
    KB_UPDATE = "kb:update"
    KB_DELETE = "kb:delete"
    KB_PERMISSIONS_MANAGE = "kb:permissions_manage"
    DOC_READ = "doc:read"
    DOC_UPLOAD = "doc:upload"
    DOC_UPDATE = "doc:update"
    DOC_DELETE = "doc:delete"
    CHUNK_INSPECT = "chunk:inspect"
    SEARCH_QUERY = "search:query"
    SEARCH_DIAGNOSTICS = "search:diagnostics"
    CHAT_QUERY = "chat:query"
    PROVIDERS_READ = "providers:read"
    PROVIDERS_MANAGE = "providers:manage"
    ANALYTICS_READ = "analytics:read"
    AUDIT_READ = "audit:read"
    EVALUATIONS_READ = "evaluations:read"
    EVALUATIONS_RUN = "evaluations:run"


ROLE_PERMISSIONS: dict[RoleEnum, frozenset[Permission]] = {
    RoleEnum.VIEWER: frozenset(
        {
            Permission.ORG_READ,
            Permission.KB_READ,
            Permission.DOC_READ,
            Permission.SEARCH_QUERY,
            Permission.CHAT_QUERY,
        }
    ),
    RoleEnum.MEMBER: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBERS_READ,
            Permission.KB_READ,
            Permission.DOC_READ,
            Permission.SEARCH_QUERY,
            Permission.CHAT_QUERY,
        }
    ),
    RoleEnum.EDITOR: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBERS_READ,
            Permission.KB_READ,
            Permission.KB_CREATE,
            Permission.KB_UPDATE,
            Permission.DOC_READ,
            Permission.DOC_UPLOAD,
            Permission.DOC_UPDATE,
            Permission.DOC_DELETE,
            Permission.SEARCH_QUERY,
            Permission.CHAT_QUERY,
            Permission.ANALYTICS_READ,
        }
    ),
    RoleEnum.ADMIN: frozenset(
        {
            Permission.ORG_READ,
            Permission.ORG_UPDATE,
            Permission.MEMBERS_READ,
            Permission.MEMBERS_MANAGE,
            Permission.KB_READ,
            Permission.KB_CREATE,
            Permission.KB_UPDATE,
            Permission.KB_DELETE,
            Permission.KB_PERMISSIONS_MANAGE,
            Permission.DOC_READ,
            Permission.DOC_UPLOAD,
            Permission.DOC_UPDATE,
            Permission.DOC_DELETE,
            Permission.CHUNK_INSPECT,
            Permission.SEARCH_QUERY,
            Permission.SEARCH_DIAGNOSTICS,
            Permission.CHAT_QUERY,
            Permission.PROVIDERS_READ,
            Permission.PROVIDERS_MANAGE,
            Permission.ANALYTICS_READ,
            Permission.AUDIT_READ,
            Permission.EVALUATIONS_READ,
            Permission.EVALUATIONS_RUN,
        }
    ),
    RoleEnum.OWNER: frozenset(Permission),
}


def has_permission(role: RoleEnum, permission: Permission) -> bool:
    """Return True if the given role grants the requested permission."""
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
