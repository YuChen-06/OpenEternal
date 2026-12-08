"""OpenEternal Web API Server.

Usage:
    uvicorn web.server.main:app --reload --port 8000
    Production: uvicorn web.server.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from openeternal import __version__
from openeternal.infrastructure.config import SecurityConfig, load_config
from openeternal.infrastructure.db.diagnostics import (
    backup_database,
    is_owned_auto_backup,
)
from openeternal.interfaces.errors import ServiceError
from web.server.auth import require_auth
from web.server.deps import _is_dev_mode, close_gateway
from web.server.rate_limit import limiter
from web.server.routers import (
    claims,
    conversations,
    db,
    evidence,
    extraction,
    graph,
    identity,
    logs,
    memory,
    recall,
    settings,
    upload,
)
from web.server.spa_static import SPAStaticFiles

app = FastAPI(
    title="OpenEternal API",
    description="个人记忆 AI 管家 — Web API",
    version=__version__,
)

# ---------------------------------------------------------------------------
# Rate limiting (slowapi)
# ---------------------------------------------------------------------------

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------

# SECURITY NOTE: CSRF Protection
# This API uses Bearer token authentication (see auth.py). CSRF protection is
# inherently mitigated because:
# 1. Bearer tokens are sent in the Authorization header, not cookies
# 2. Browser same-origin policy blocks cross-origin requests without CORS
# 3. For cookie-based auth, a CSRF middleware (e.g., fastapi-csrf) would be needed
# If switching to cookie-based sessions, add CSRF token validation.

_env = os.getenv("OPENETERNAL_ENV", "production")
_cors_origins = os.getenv(
    "OPENETERNAL_CORS_ORIGINS",
    "" if _env != "development" else "http://localhost:5173,http://127.0.0.1:5173",
).split(",")
# Filter out empty strings that result from splitting an empty default
_cors_origins = [o.strip() for o in _cors_origins if o.strip()]

# In production with empty origins, block all cross-origin requests
if not _cors_origins and _env != "development":
    # No CORS middleware — browser cross-origin requests will be blocked
    pass
else:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization"],
    )

# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "error": exc.detail, "error_code": str(exc.status_code)},
        headers=exc.headers,
    )


@app.exception_handler(ServiceError)
async def service_error_handler(request: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"success": False, "error": exc.message, "error_code": exc.code},
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled server error")
    return JSONResponse(
        status_code=500,
        content={"success": False, "error": "Internal server error",
                 "error_code": "internal_error"},
    )


# ---------------------------------------------------------------------------
# Security headers middleware
# ---------------------------------------------------------------------------

_config = load_config()
_csp_policy = _config.security.csp_policy if _config else SecurityConfig().csp_policy
_x_frame_options = _config.security.x_frame_options if _config else "DENY"


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = _x_frame_options
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # HSTS when enabled via config
    if _config and _config.security and _config.security.hsts_enabled:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )

    # CSP - only for non-API routes (frontend)
    if not request.url.path.startswith("/api/"):
        response.headers["Content-Security-Policy"] = _csp_policy

    return response


# ---------------------------------------------------------------------------
# Request logging middleware
# ---------------------------------------------------------------------------


def _upload_route(path: str) -> str | None:
    path = path.partition("?")[0].rstrip("/")
    if path.endswith("/api/upload"):
        return "/api/upload"
    if "/api/files/" in path or path.endswith("/api/files"):
        return "/api/files/{filename}"
    return None


class _UploadAccessLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, protocol, status_code = record.args
            route = _upload_route(path) if isinstance(path, str) else None
            if route is not None:
                record.args = (client, method, route, protocol, status_code)
        return True


logging.getLogger("uvicorn.access").addFilter(_UploadAccessLogFilter())


@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.monotonic()
    upload_route = _upload_route(request.url.path)
    try:
        response = await call_next(request)
    except Exception as exc:
        if upload_route is None:
            raise
        response = await unhandled_error_handler(request, exc)

    if upload_route is not None:
        response.headers["Cache-Control"] = "private, no-store"
    route = upload_route or getattr(request.scope.get("route"), "path", None) or "<unmatched>"
    duration_ms = (time.monotonic() - start) * 1000
    logger.info(
        "{} {} -> {} ({:.1f}ms)", request.method, route, response.status_code, duration_ms,
    )
    return response


# ---------------------------------------------------------------------------
# Routers (file routes require bearer auth in every environment)
# ---------------------------------------------------------------------------

_auth = [Depends(require_auth)]

app.include_router(recall.router, dependencies=_auth)
app.include_router(evidence.router, dependencies=_auth)
app.include_router(claims.router, dependencies=_auth)
app.include_router(graph.router, dependencies=_auth)
app.include_router(conversations.router, dependencies=_auth)
app.include_router(settings.router, dependencies=_auth)
app.include_router(db.router, dependencies=_auth)
app.include_router(extraction.router, dependencies=_auth)
app.include_router(identity.router, dependencies=_auth)
app.include_router(logs.router, dependencies=_auth)
app.include_router(memory.router, dependencies=_auth)
app.include_router(upload.router)


# ---------------------------------------------------------------------------
# Shared DB stats helper
# ---------------------------------------------------------------------------


def _get_db_stats() -> tuple[bool, dict[str, object]]:
    """Get database statistics shared by health and status endpoints.

    Returns (connected, stats_dict).  The caller decides which fields to
    expose -- this function owns only the queries so they stay DRY.
    """
    stats: dict[str, object] = {}
    connected = False
    try:
        from datetime import datetime, timedelta, timezone

        from sqlalchemy import func, select, text

        from openeternal.infrastructure.db.connection import get_engine
        from openeternal.infrastructure.db.models import (
            ClaimORM,
            ClaimRelationORM,
            EvidenceORM,
            OperationLogORM,
            PersonORM,
        )
        from openeternal.utils.time import utc_now_iso

        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            connected = True

            # Aggregate counts
            stats["evidence_count"] = (
                conn.scalar(select(func.count(EvidenceORM.id))) or 0
            )
            stats["claim_count"] = (
                conn.scalar(select(func.count(ClaimORM.id))) or 0
            )
            stats["relation_count"] = (
                conn.scalar(select(func.count(ClaimRelationORM.id))) or 0
            )
            stats["person_count"] = (
                conn.scalar(select(func.count(PersonORM.id))) or 0
            )

            # Coverage: percentage of claims with at least one relation
            claims_with_relations = conn.scalar(
                select(func.count(func.distinct(ClaimRelationORM.source_claim_id)))
            ) or 0
            claim_count = stats["claim_count"]
            stats["coverage_pct"] = (
                round(claims_with_relations / claim_count * 100, 1)
                if claim_count > 0
                else 0.0
            )

            # Table sizes
            table_sizes: dict[str, int] = {}
            for name, model_cls in [
                ("evidence", EvidenceORM),
                ("claims", ClaimORM),
                ("relations", ClaimRelationORM),
                ("persons", PersonORM),
            ]:
                table_sizes[name] = (
                    conn.scalar(select(func.count(model_cls.id))) or 0
                )
            stats["table_sizes"] = table_sizes

            # Last extraction timestamp
            stats["last_extraction"] = conn.scalar(
                select(func.max(ClaimORM.created_at))
            )

            # Recent errors (last 24h)
            now = utc_now_iso()
            try:
                now_dt = datetime.fromisoformat(now)
            except (ValueError, TypeError):
                now_dt = datetime.now(timezone.utc)
            cutoff = (now_dt - timedelta(hours=24)).isoformat()
            stats["recent_errors_24h"] = (
                conn.scalar(
                    select(func.count(OperationLogORM.id)).where(
                        OperationLogORM.status == "error",
                        OperationLogORM.created_at >= cutoff,
                    )
                )
                or 0
            )

            # Database file size
            db_file_size_bytes: int | None = None
            try:
                from openeternal.infrastructure.paths import get_data_dir
                db_path = get_data_dir() / "db" / "openeternal.db"
                if db_path.exists():
                    db_file_size_bytes = db_path.stat().st_size
            except Exception:
                logger.warning("Failed to get database file size")
            stats["db_file_size_bytes"] = db_file_size_bytes

    except Exception:
        logger.warning("Failed to get database stats")
        connected = False
    return connected, stats


# ---------------------------------------------------------------------------
# DB status endpoint (detailed)
# ---------------------------------------------------------------------------


@app.get("/api/db/status", dependencies=_auth)
def db_status() -> dict[str, object]:
    """Comprehensive database status: counts, coverage, file size, errors."""
    connected, stats = _get_db_stats()
    if not connected:
        return {"success": False, "database": False}
    return {"success": True, "database": True, **stats}


# ---------------------------------------------------------------------------
# Health endpoint (lightweight)
# ---------------------------------------------------------------------------


@app.get("/api/health")
@limiter.exempt
def health() -> dict[str, object]:
    """Lightweight health check: DB connectivity only (no aggregate queries)."""
    connected = False
    try:
        from sqlalchemy import text

        from openeternal.infrastructure.db.connection import get_engine

        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            connected = True
    except Exception:
        logger.warning("Health check: database connectivity failed")
    return {
        "status": "ok" if connected else "degraded",
        "version": __version__,
        "database": connected,
    }


# ---------------------------------------------------------------------------
# Static files (production: serve built frontend)
# ---------------------------------------------------------------------------

_dist = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
if _dist.is_dir():
    app.mount("/", SPAStaticFiles(directory=str(_dist), html=True), name="static")


# ---------------------------------------------------------------------------
# Shutdown: close LLM gateway HTTP client
# ---------------------------------------------------------------------------


@app.on_event("shutdown")
async def shutdown_event() -> None:
    await close_gateway()


# ---------------------------------------------------------------------------
# Startup: auto-backup
# ---------------------------------------------------------------------------


@app.on_event("startup")
async def auto_backup_on_startup() -> None:
    """Run a database backup if the last one is older than the configured interval.

    Controlled by the ``[backup]`` section in ``config.toml``::

        [backup]
        enabled = true
        interval_hours = 24
        max_backups = 7
    """
    # Security mode warning
    if _is_dev_mode():
        logger.warning(
            "OPENETERNAL_ENV=development — authentication is DISABLED. "
            "Do NOT use this mode in production."
        )

    try:
        from datetime import datetime, timezone

        from openeternal.infrastructure.config import load_config as _load_cfg
        from openeternal.infrastructure.paths import get_exports_dir, get_sqlite_db_path

        cfg = _load_cfg()
        if cfg is None or not cfg.backup.enabled:
            return

        backup_dir = get_exports_dir() / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        source_db = get_sqlite_db_path(None, create_parent=False)

        # Find most recent backup by modification time
        existing_backups = sorted(
            (
                path
                for path in backup_dir.glob("*.db")
                if is_owned_auto_backup(path, source_db=source_db)
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

        now = datetime.now(timezone.utc)
        interval_seconds = cfg.backup.interval_hours * 3600

        needs_backup = True
        if existing_backups:
            last_mtime = datetime.fromtimestamp(
                existing_backups[0].stat().st_mtime, tz=timezone.utc
            )
            age_seconds = (now - last_mtime).total_seconds()
            if age_seconds < interval_seconds:
                needs_backup = False
                logger.info(
                    "Auto-backup skipped: last backup is {:.0f}h old (interval={}h)",
                    age_seconds / 3600,
                    cfg.backup.interval_hours,
                )

        if needs_backup:
            try:
                result = backup_database()
                logger.info(
                    "Auto-backup created: {} ({} bytes)",
                    result["backup_path"],
                    result["bytes"],
                )
            except FileNotFoundError:
                logger.warning("Auto-backup skipped: database file not found")
                return
            except Exception:
                logger.exception("Auto-backup failed")
                return

        # Clean up old backups (keep last N)
        all_backups = sorted(
            (
                path
                for path in backup_dir.glob("*.db")
                if is_owned_auto_backup(path, source_db=source_db)
            ),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if len(all_backups) > cfg.backup.max_backups:
            for stale in all_backups[cfg.backup.max_backups :]:
                try:
                    stale.unlink()
                    logger.info("Removed old backup: {}", stale.name)
                except OSError:
                    logger.warning("Failed to remove old backup: {}", stale.name)

    except Exception:
        logger.exception("Auto-backup startup hook failed")
