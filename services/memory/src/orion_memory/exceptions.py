"""Normalized exceptions for ORION's Geniffy memory layer."""

from __future__ import annotations

from typing import Any

from geniffy._errors import (
    APIConnectionError,
    AuthenticationError,
    BadRequestError,
    GeniffyError,
    InternalServerError,
    NotFoundError,
    RateLimitError,
    UnreadableError,
    UsageLimitError,
)


class OrionMemoryError(Exception):
    """Base exception for ORION persistent engineering memory operations."""

    retryable: bool = False
    code: str = "memory_error"

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
        retry_after: float | None = None,
        detail: Any = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id
        self.retry_after = retry_after
        self.detail = detail


class MemoryDisabledError(OrionMemoryError):
    code = "memory_disabled"


class MemoryAuthError(OrionMemoryError):
    code = "memory_auth_error"


class MemoryNotFoundError(OrionMemoryError):
    code = "memory_not_found"


class MemoryValidationError(OrionMemoryError):
    code = "memory_validation_error"


class MemoryRateLimitError(OrionMemoryError):
    retryable = True
    code = "memory_rate_limited"


class MemoryUsageLimitError(OrionMemoryError):
    retryable = False
    code = "memory_usage_limit"


class MemoryUnavailableError(OrionMemoryError):
    retryable = True
    code = "memory_unavailable"


class MemoryCircuitOpenError(MemoryUnavailableError):
    retryable = True
    code = "memory_circuit_open"


def normalize_geniffy_error(exc: Exception) -> OrionMemoryError:
    """Maps official Geniffy SDK exceptions and transport failures to OrionMemoryError."""
    if isinstance(exc, OrionMemoryError):
        return exc
    if isinstance(exc, AuthenticationError):
        return MemoryAuthError(
            "Geniffy authentication failed; verify GENIFFY_API_KEY configuration.",
            status_code=getattr(exc, "status", getattr(exc, "status_code", 401)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, NotFoundError):
        return MemoryNotFoundError(
            str(exc),
            status_code=getattr(exc, "status", getattr(exc, "status_code", 404)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, RateLimitError):
        return MemoryRateLimitError(
            str(exc),
            status_code=getattr(exc, "status", getattr(exc, "status_code", 429)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, UsageLimitError):
        return MemoryUsageLimitError(
            str(exc),
            status_code=getattr(exc, "status", getattr(exc, "status_code", 402)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, (BadRequestError, UnreadableError, ValueError)):
        return MemoryValidationError(
            str(exc),
            status_code=getattr(exc, "status", getattr(exc, "status_code", 400)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, (APIConnectionError, InternalServerError, TimeoutError)):
        return MemoryUnavailableError(
            str(exc) or "Geniffy service temporarily unavailable.",
            status_code=getattr(exc, "status", getattr(exc, "status_code", 503)),
            request_id=getattr(exc, "request_id", None),
        )
    if isinstance(exc, GeniffyError):
        status = getattr(exc, "status", getattr(exc, "status_code", None))
        cls = MemoryUnavailableError if (status is None or status >= 500) else OrionMemoryError
        return cls(
            str(exc),
            status_code=status,
            request_id=getattr(exc, "request_id", None),
        )
    return MemoryUnavailableError(str(exc) or type(exc).__name__)
