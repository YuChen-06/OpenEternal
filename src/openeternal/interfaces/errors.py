"""Unified service-layer errors.

Replaces the mixed error handling across CLI (typer.BadParameter),
MCP (dict with error_code), and future Web (HTTP status codes).
Each interface layer catches these and translates to its own format.
"""

from __future__ import annotations


class ServiceError(Exception):
    """Base class for all service-layer errors."""

    code: str = "service_error"
    status_code: int = 500

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict[str, str | bool]:
        return {"success": False, "error": self.message, "error_code": self.code}


class NotFoundError(ServiceError):
    """Requested resource does not exist."""

    code = "not_found"
    status_code = 404


class ValidationError(ServiceError):
    """Input validation failed."""

    code = "validation_error"
    status_code = 400


class PermissionError(ServiceError):
    """Operation not permitted (path traversal, auth, etc.)."""

    code = "permission_denied"
    status_code = 403


class ConflictError(ServiceError):
    """Resource state conflict (e.g., duplicate claim)."""

    code = "conflict"
    status_code = 409
