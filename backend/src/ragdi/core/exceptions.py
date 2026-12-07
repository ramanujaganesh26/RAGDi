"""Domain and HTTP exception hierarchy for RAGDi."""

from __future__ import annotations

from typing import Any


class RAGDiError(Exception):
    """Base application exception mapped cleanly to structured API errors."""

    status_code: int = 500
    error_code: str = "internal_error"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code
        self.details = details or {}


class AuthenticationError(RAGDiError):
    status_code = 401
    error_code = "authentication_failed"


class AuthorizationError(RAGDiError):
    status_code = 403
    error_code = "forbidden"


class NotFoundError(RAGDiError):
    status_code = 404
    error_code = "not_found"


class ConflictError(RAGDiError):
    status_code = 409
    error_code = "conflict"


class ValidationError(RAGDiError):
    status_code = 422
    error_code = "validation_error"


class RateLimitError(RAGDiError):
    status_code = 429
    error_code = "rate_limit_exceeded"


class ProviderError(RAGDiError):
    status_code = 502
    error_code = "provider_unavailable"
