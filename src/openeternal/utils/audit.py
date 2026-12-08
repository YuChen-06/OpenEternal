"""Operation audit trail - 记录 CLI 命令调用"""

from __future__ import annotations

import functools
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import typer
from loguru import logger
from sqlalchemy.orm import Session

from openeternal.infrastructure.db.models import OperationLogORM
from openeternal.utils.ids import uuid7_str
from openeternal.utils.json import json_dumps
from openeternal.utils.time import utc_now_iso

_SENSITIVE_KEY_RE = re.compile(
    r"(^|[_\-])(key|token|password|secret|api_key|apikey|credential|authorization)([_\-]|$)",
    re.IGNORECASE,
)


def _safe_params(params: dict[str, Any]) -> dict[str, Any]:
    """Redact sensitive parameter values."""
    result: dict[str, Any] = {}
    for k, v in params.items():
        if _SENSITIVE_KEY_RE.search(k):
            result[k] = "***"
        else:
            result[k] = v
    return result


def _json_default(obj: Any) -> Any:
    """Custom JSON serializer for non-standard types."""
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, Enum):
        return obj.value
    return str(obj)


@dataclass
class OperationContext:
    command_group: str
    command_name: str
    source: str = "cli"
    params: dict[str, Any] = field(default_factory=dict)
    status: str = "success"
    error_message: str | None = None
    rows_affected: int | None = None

    def to_orm(self, duration_ms: int) -> OperationLogORM:
        now = utc_now_iso()
        safe = _safe_params(self.params)
        return OperationLogORM(
            id=uuid7_str(),
            timestamp=now,
            command_group=self.command_group,
            command_name=self.command_name,
            params_json=(
                json_dumps(safe, default=_json_default) if safe else None
            ),
            duration_ms=duration_ms,
            status=self.status,
            error_message=self.error_message,
            rows_affected=self.rows_affected,
            source=self.source,
            created_at=now,
        )


def write_operation_log(session: Session, ctx: OperationContext, duration_ms: int) -> None:
    """Best-effort write to operation_log. Never raises."""
    try:
        orm = ctx.to_orm(duration_ms)
        session.add(orm)
        session.commit()
    except Exception:
        logger.warning("Failed to write operation audit log", exc_info=True)
        try:
            session.rollback()
        except Exception:
            logger.warning("session rollback failed", exc_info=True)


def _write_audit_log(ctx: OperationContext, start: float) -> None:
    """Best-effort audit log write. Never raises."""
    duration_ms = int((time.monotonic() - start) * 1000)
    try:
        from openeternal.infrastructure.db.connection import open_session

        audit_session = open_session()
        try:
            write_operation_log(audit_session, ctx, duration_ms)
        finally:
            audit_session.close()
    except Exception:
        logger.warning("Failed to write audit log", exc_info=True)


def _audited_impl(
    group: str,
    name: str,
    *,
    source: str = "cli",
    handle_result: Callable[[Any, OperationContext], None] | None = None,
) -> Any:
    """Shared decorator factory for audited commands/tools.

    Args:
        group: Command group name.
        name: Command/tool name.
        source: "cli" or "mcp".
        handle_result: Optional callback to inspect result and update ctx.
    """

    def decorator(fn: Any) -> Any:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> Any:
            start = time.monotonic()
            ctx = OperationContext(
                command_group=group,
                command_name=name,
                source=source,
                params=kwargs if source == "cli" else {},
            )
            try:
                result = fn(*args, **kwargs)
                if handle_result is not None:
                    handle_result(result, ctx)
                else:
                    ctx.status = "success"
                return result
            except typer.Exit as exc:
                if source == "cli":
                    ctx.status = "success" if exc.exit_code == 0 else "error"
                    if exc.exit_code != 0:
                        ctx.error_message = str(exc) or f"exit code {exc.exit_code}"
                raise
            except Exception as exc:
                ctx.status = "error"
                ctx.error_message = "internal_error" if source == "mcp" else str(exc)[:2000] or None
                raise
            finally:
                _write_audit_log(ctx, start)

        return wrapper

    return decorator


def _mcp_result_handler(result: Any, ctx: OperationContext) -> None:
    """Inspect MCP tool result and update audit context."""
    if isinstance(result, dict):
        if result.get("success", True):
            ctx.status = "success"
        else:
            ctx.status = "error"
            ctx.error_message = result.get("error_code") or "internal_error"
        ctx.rows_affected = result.get("rows_affected")
    else:
        ctx.status = "success"


def audited_command(group: str, name: str) -> Any:
    """Decorator for Typer commands that automatically logs to operation_log.

    Usage (decorator order matters -- audited_command must be BELOW @app.command):
        @app.command("name")
        @audited_command("group", "name")
        def my_command(...):
            ...
    """
    return _audited_impl(group, name, source="cli")


def audited_mcp_tool(group: str, name: str) -> Any:
    """Record MCP tool metadata in operation_log without argument values or error text.

    Usage:
        @mcp.tool()
        @audited_mcp_tool("mcp", "tool_name")
        def my_tool(...) -> dict[str, Any]:
            ...
    """
    return _audited_impl(group, name, source="mcp", handle_result=_mcp_result_handler)
