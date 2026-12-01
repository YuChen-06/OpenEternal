"""Settings API routes — LLM config, Dream config, file operations."""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import sys
from urllib.parse import urlparse

import tomllib
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field

from openeternal.infrastructure.config import (
    AppConfig,
    DreamConfig,
    ProviderConfig,
    get_config_path,
    load_config,
    mask_api_key,
    save_config,
)
from web.server.deps import ok, validate_file_path
from web.server.routers.db import require_admin
from web.server.schemas import (
    DreamSettingsResponse,
    DreamSettingsUpdate,
    LLMProviderResponse,
    LLMSettingsResponse,
    LLMSettingsUpdate,
)


class RawTomlUpdateRequest(BaseModel):
    content: str = Field(..., max_length=65536)


class OpenFileRequest(BaseModel):
    path: str = Field(..., max_length=4096)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _save_config_and_handle_error(config: AppConfig, context: str) -> None:
    """Save config and raise HTTPException on failure."""
    try:
        save_config(config)
    except Exception:
        logger.exception("Failed to save {} config", context)
        raise HTTPException(status_code=500, detail="Failed to save config") from None


@router.get("/llm", response_model=LLMSettingsResponse)
def get_llm_settings() -> LLMSettingsResponse:
    """Return current LLM settings (API keys masked)."""
    config = load_config()
    if config is None:
        return LLMSettingsResponse(
            default_provider="ollama",
            providers={
                "ollama": LLMProviderResponse(
                    base_url="http://localhost:11434",
                    model="llama3",
                ),
            },
        )

    providers: dict[str, LLMProviderResponse] = {}
    for name, pc in config.llm_providers.items():
        providers[name] = LLMProviderResponse(
            base_url=pc.base_url,
            model=pc.model,
            api_key=mask_api_key(pc.api_key),
            temperature=pc.temperature,
            extra_body=pc.extra_body,
        )

    return LLMSettingsResponse(
        default_provider=config.default_provider,
        providers=providers,
    )


@router.put("/llm", response_model=LLMSettingsResponse, dependencies=[Depends(require_admin)])
def update_llm_settings(req: LLMSettingsUpdate) -> LLMSettingsResponse:
    """Update LLM settings and write to config.toml."""
    existing = load_config()
    dream = existing.dream if existing else DreamConfig()

    # Warn if saving with test_provider — likely a stale read-back
    if req.default_provider == "test_provider":
        logger.warning(
            "LLM settings save requested with test_provider — "
            "this may indicate stale config was loaded. "
            "Consider resetting to defaults."
        )

    providers: dict[str, ProviderConfig] = {}
    for name, p in req.providers.items():
        providers[name] = ProviderConfig(
            base_url=p.base_url,
            model=p.model,
            api_key=p.api_key,
            temperature=p.temperature,
            extra_body=p.extra_body,
        )

    config = AppConfig(
        default_provider=req.default_provider,
        llm_providers=providers,
        dream=dream,
    )

    _save_config_and_handle_error(config, "LLM")

    # Return the saved config with masked keys
    return LLMSettingsResponse(
        default_provider=config.default_provider,
        providers={
            name: LLMProviderResponse(
                base_url=pc.base_url,
                model=pc.model,
                api_key=mask_api_key(pc.api_key),
                temperature=pc.temperature,
                extra_body=pc.extra_body,
            )
            for name, pc in providers.items()
        },
    )


@router.get("/dream", response_model=DreamSettingsResponse)
def get_dream_settings() -> DreamSettingsResponse:
    """Return Dream configuration."""
    config = load_config()
    d = config.dream if config else DreamConfig()
    return DreamSettingsResponse(
        trigger_mode=d.trigger_mode,
        idle_minutes=d.idle_minutes,
        cron=d.cron,
        halflife_days=d.halflife_days,
    )


@router.put("/dream", response_model=DreamSettingsResponse, dependencies=[Depends(require_admin)])
def update_dream_settings(req: DreamSettingsUpdate) -> DreamSettingsResponse:
    """Update Dream settings and write to config.toml."""
    existing = load_config()
    llm_providers = existing.llm_providers if existing else {}
    default_provider = existing.default_provider if existing else "ollama"

    dream = DreamConfig(
        trigger_mode=req.trigger_mode,
        idle_minutes=req.idle_minutes,
        cron=req.cron,
        halflife_days=req.halflife_days,
    )

    config = AppConfig(
        default_provider=default_provider,
        llm_providers=llm_providers,
        dream=dream,
    )

    _save_config_and_handle_error(config, "Dream")

    return DreamSettingsResponse(
        trigger_mode=dream.trigger_mode,
        idle_minutes=dream.idle_minutes,
        cron=dream.cron,
        halflife_days=dream.halflife_days,
    )


@router.get("/llm/health")
def llm_health() -> dict[str, object]:
    """Check if LLM provider is configured (no actual connection test)."""
    config = load_config()
    if config is None:
        return ok(configured=False, provider=None, model=None, message="No config found")

    provider = config.default_provider
    provider_config = config.llm_providers.get(provider)
    if provider_config is None:
        return ok(configured=False, provider=provider, model=None, message="Provider not configured")

    return ok(
        configured=True,
        provider=provider,
        model=provider_config.model,
        base_url=provider_config.base_url,
        message="Provider configured",
    )


class LLMTestRequest(BaseModel):
    """Request to test LLM provider connection."""
    provider: str | None = Field(
        default=None,
        description="Provider name to test (default: use default_provider)",
    )


class LLMTestResponse(BaseModel):
    """Response from LLM provider test."""
    success: bool
    provider: str
    model: str
    latency_ms: float | None = None
    error: str | None = None


@router.post("/llm/test", response_model=LLMTestResponse, dependencies=[Depends(require_admin)])
async def test_llm_connection(req: LLMTestRequest) -> LLMTestResponse:
    """Test LLM provider connectivity by sending a minimal request."""
    import time

    from openeternal.infrastructure.config import load_llm_config
    from openeternal.infrastructure.llm.gateway import LLMGateway, LLMProvider

    config = load_llm_config(req.provider)
    if config is None:
        return LLMTestResponse(
            success=False,
            provider=req.provider or "default",
            model="",
            error="No LLM configuration found",
        )

    gateway = None
    t0 = time.time()
    try:
        provider_enum = LLMProvider(config.provider)
        gateway = LLMGateway(
            provider_enum,
            base_url=config.base_url,
            api_key=config.api_key,
            model=config.model,
        )

        # Send a minimal test message
        await gateway.chat_completion(
            messages=[{"role": "user", "content": "Say 'ok' in one word."}],
            max_tokens=10,
            temperature=0,
        )
        latency_ms = (time.time() - t0) * 1000

        return LLMTestResponse(
            success=True,
            provider=config.provider,
            model=config.model,
            latency_ms=round(latency_ms, 1),
        )
    except ValueError as exc:
        latency_ms = (time.time() - t0) * 1000
        return LLMTestResponse(
            success=False,
            provider=config.provider,
            model=config.model,
            latency_ms=round(latency_ms, 1),
            error=f"Unknown provider: {exc}",
        )
    except Exception as exc:
        latency_ms = (time.time() - t0) * 1000
        return LLMTestResponse(
            success=False,
            provider=config.provider,
            model=config.model,
            latency_ms=round(latency_ms, 1),
            error=str(exc)[:200],
        )
    finally:
        if gateway:
            await gateway.close()


def _mask_toml_keys(content: str) -> str:
    """Mask API key values in TOML content for safe display."""
    # Match lines like: api_key = "sk-abc123" or api_key='sk-abc123'
    return re.sub(
        r'(api_key\s*=\s*["\'])([^"\']{8,})(["\'])',
        lambda m: m.group(1) + m.group(2)[:4] + "****" + m.group(2)[-4:] + m.group(3),
        content,
    )


@router.get("/toml")
def get_raw_toml() -> dict[str, str]:
    """Return raw config.toml content (absolute path). API keys are masked."""
    path = get_config_path()
    abs_path = str(path.resolve())
    if not path.exists():
        return {"content": "", "path": abs_path}
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        content = ""
    return {"content": _mask_toml_keys(content), "path": abs_path}


def _validate_toml_content(parsed: dict) -> None:
    """Validate TOML content for security."""
    llm = parsed.get("llm", {})
    base_url = llm.get("base_url", "")
    if base_url:
        parsed_url = urlparse(base_url)
        if parsed_url.scheme not in ("http", "https"):
            raise ValueError(f"Invalid base_url scheme: {parsed_url.scheme}")
    # Check provider base_urls
    providers = llm.get("providers", {})
    if isinstance(providers, dict):
        for name, pconf in providers.items():
            if isinstance(pconf, dict):
                url = pconf.get("base_url", "")
                if url:
                    scheme = urlparse(url).scheme
                    if scheme not in ("http", "https"):
                        raise ValueError(f"Invalid base_url in provider '{name}': {scheme}")


@router.put("/toml", dependencies=[Depends(require_admin)])
def update_raw_toml(body: RawTomlUpdateRequest) -> dict[str, bool]:
    """Write raw content directly to config.toml.

    Validates TOML syntax and requires at minimum a [llm] section.
    Rejects bodies larger than 64 KB. Masks API keys in any echoed content.
    """
    content = body.content
    path = get_config_path()

    # Validate TOML syntax
    try:
        parsed = tomllib.loads(content)
    except tomllib.TOMLDecodeError as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid TOML syntax: {e}",
        ) from e

    # Structural validation: must have [llm] section
    if not isinstance(parsed.get("llm"), dict):
        raise HTTPException(
            status_code=400,
            detail="TOML must contain a [llm] section",
        )

    # Semantic validation (base_url scheme, etc.)
    try:
        _validate_toml_content(parsed)
    except ValueError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e),
        ) from e

    # Backup and write
    if path.exists():
        backup = path.with_suffix(".toml.bak")
        with contextlib.suppress(OSError):
            backup.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")

    path.write_text(content, encoding="utf-8")
    logger.info("Raw TOML updated via API: {}", path)
    return ok()


SAFE_EXTENSIONS = {".txt", ".toml", ".log", ".json", ".md", ".csv", ".yaml", ".yml"}
BLOCKED_EXTENSIONS = {".exe", ".bat", ".sh", ".ps1", ".cmd", ".com", ".msi", ".dll"}


@router.post("/open-file", dependencies=[Depends(require_admin)])
def open_file_in_explorer(body: OpenFileRequest) -> dict[str, str]:
    """Open a file or directory in the system file manager.

    Security: only paths within the .openeternal/ data directory are allowed.
    Executable and disallowed file types are rejected.
    """
    from openeternal.infrastructure.paths import get_data_dir

    file_path = body.path
    data_dir = get_data_dir().resolve()
    target = validate_file_path(file_path, data_dir)

    # Security: extension allowlist
    if target.suffix.lower() in BLOCKED_EXTENSIONS:
        raise HTTPException(status_code=403, detail=f"Cannot open executable file: {target.name}")
    if target.suffix.lower() not in SAFE_EXTENSIONS:
        raise HTTPException(status_code=403, detail=f"File type not allowed: {target.suffix}")

    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
    except Exception:
        logger.exception("Failed to open file: {}", target)
        # SECURITY: Do not leak exception details to the client
        raise HTTPException(
            status_code=500,
            detail="Failed to open file",
        ) from None

    return ok(path=str(target))


@router.get("/data-dir")
def get_data_dir_info() -> dict[str, object]:
    """Return data directory paths and existence status."""
    from openeternal.infrastructure.paths import get_data_dir

    data_dir = get_data_dir().resolve()
    uploads_dir = data_dir / "uploads"
    exports_dir = data_dir / "exports"
    db_dir = data_dir / "db"

    return ok(
        data_dir=str(data_dir),
        uploads_dir=str(uploads_dir),
        exports_dir=str(exports_dir),
        db_dir=str(db_dir),
        uploads_exists=uploads_dir.exists(),
        exports_exists=exports_dir.exists(),
    )
