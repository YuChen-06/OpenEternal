"""Shared dependencies for web server routers."""

from __future__ import annotations

import hashlib
import os
import sys
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Annotated, Any, TypeVar

from fastapi import Depends, HTTPException

T = TypeVar("T")


def _is_dev_mode() -> bool:
    """Return True only when OPENETERNAL_ENV is explicitly 'development'."""
    return os.getenv("OPENETERNAL_ENV", "production") == "development"


def require_entity(entity: T | None, name: str = "Entity") -> T:
    """Require an entity to exist, raising 404 if not found."""
    if entity is None:
        raise HTTPException(status_code=404, detail=f"{name} not found")
    return entity


def parse_ids_param(ids: str, max_count: int = 100) -> list[str]:
    """Parse comma-separated IDs with limit."""
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    return id_list[:max_count]


def ok(**kwargs: Any) -> dict[str, Any]:
    """Return a successful API response envelope."""
    return {"success": True, **kwargs}


def validate_file_path(file_path: str, base_dir: Path) -> Path:
    """Resolve and validate a file path stays within base_dir."""
    target = Path(file_path).expanduser().resolve()
    if not target.is_relative_to(base_dir.resolve()):
        raise HTTPException(status_code=403, detail="Path outside allowed directory")
    if target.is_symlink():
        raise HTTPException(status_code=403, detail="Symlinks are not allowed")
    return target


from openeternal.core.chat.chat_service import ChatService
from openeternal.infrastructure.config import load_llm_config
from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider
from openeternal.interfaces.service import ServiceContext


def _get_db_path() -> str | None:
    """Return DB path from env, or None for default."""
    return os.getenv("OPENETERNAL_DB_PATH")


def _make_service_context(readonly: bool = False) -> Generator[ServiceContext, None, None]:
    """FastAPI-compatible generator dependency."""
    ctx = ServiceContext(_get_db_path(), readonly=readonly)
    ctx.__enter__()
    exc_info = (None, None, None)
    try:
        yield ctx
    except BaseException:
        exc_info = sys.exc_info()
        raise
    finally:
        ctx.__exit__(*exc_info)


def _rw_context() -> Generator[ServiceContext, None, None]:
    yield from _make_service_context(readonly=False)


def _ro_context() -> Generator[ServiceContext, None, None]:
    yield from _make_service_context(readonly=True)


ServiceCtx = Annotated[ServiceContext, Depends(_rw_context)]
ReadOnlyCtx = Annotated[ServiceContext, Depends(_ro_context)]


def _chat_service(ctx: ServiceCtx) -> Generator[ChatService, None, None]:
    """FastAPI dependency that yields a ChatService bound to the request session."""
    yield ChatService(ctx.session, get_gateway())


ChatSvc = Annotated[ChatService, Depends(_chat_service)]


# ---------------------------------------------------------------------------
# Shared LLM gateway singleton (config-hash invalidation)
# ---------------------------------------------------------------------------

_gateway: LLMGateway | None = None
_gateway_config_hash: str = ""
_gateway_lock = threading.Lock()


def get_gateway() -> LLMGateway:
    """Get or create LLM gateway (cached, auto-refreshes on config change)."""
    global _gateway, _gateway_config_hash
    cfg = load_llm_config()
    cfg_hash = hashlib.sha256(
        f"{cfg.provider}:{cfg.base_url}:{cfg.model}".encode()
    ).hexdigest()

    if _gateway is not None and _gateway_config_hash == cfg_hash:
        return _gateway

    with _gateway_lock:
        if _gateway is not None and _gateway_config_hash == cfg_hash:
            return _gateway
        provider = LLMProvider(cfg.provider)
        _gateway = LLMGateway(
            provider,
            base_url=cfg.base_url,
            api_key=cfg.api_key,
            model=cfg.model,
        )
        _gateway_config_hash = cfg_hash
        return _gateway


async def close_gateway() -> None:
    """Close the cached gateway on shutdown."""
    global _gateway
    if _gateway is not None:
        await _gateway.close()
        _gateway = None
