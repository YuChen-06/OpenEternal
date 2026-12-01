from __future__ import annotations

import re
import threading
import tomllib  # type: ignore[import-not-found]  # stdlib 3.11+, stubs missing in some envs
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import tomli_w
from loguru import logger

from openeternal.infrastructure.paths import get_data_dir

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LLMConfig:
    provider: str
    base_url: str
    model: str
    api_key: str | None
    temperature: float | None = None
    extra_body: dict | None = None


@dataclass(frozen=True)
class ProviderConfig:
    base_url: str
    model: str
    api_key: str | None = None
    temperature: float | None = None
    extra_body: dict | None = None


@dataclass(frozen=True)
class DreamConfig:
    trigger_mode: str = "manual"
    idle_minutes: int = 30
    cron: str = "0 3 * * *"
    halflife_days: int = 180
    outdated_threshold: float = 0.3


@dataclass(frozen=True)
class RateLimitConfig:
    """Rate limit configuration."""

    default: str = "60/minute"
    chat: str = "10/minute"
    extraction: str = "5/minute"
    upload: str = "20/minute"


@dataclass(frozen=True)
class ExtractionConfig:
    """Extraction configuration."""

    default_min_confidence: float = 0.6
    max_evidence_per_run: int = 10000
    max_context_window: int = 20


@dataclass(frozen=True)
class PaginationConfig:
    """Pagination limits."""

    conversations_max: int = 200
    messages_max: int = 500
    claims_max: int = 200
    evidence_max: int = 200


@dataclass(frozen=True)
class SecurityConfig:
    """Security configuration."""

    csp_policy: str = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    )
    hsts_enabled: bool = False
    x_frame_options: str = "DENY"


@dataclass(frozen=True)
class BackupConfig:
    """Auto-backup configuration."""

    enabled: bool = True
    interval_hours: int = 24
    max_backups: int = 7


@dataclass(frozen=True)
class AppConfig:
    default_provider: str = "ollama"
    llm_providers: dict[str, ProviderConfig] = field(default_factory=dict)
    dream: DreamConfig = field(default_factory=DreamConfig)
    rate_limits: RateLimitConfig = field(default_factory=RateLimitConfig)
    extraction: ExtractionConfig = field(default_factory=ExtractionConfig)
    pagination: PaginationConfig = field(default_factory=PaginationConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    backup: BackupConfig = field(default_factory=BackupConfig)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_config(config: AppConfig) -> list[str]:
    """Validate configuration values. Returns list of warnings."""
    warnings: list[str] = []

    if not config.default_provider:
        warnings.append("LLM default_provider is empty")

    if (
        config.default_provider
        and config.llm_providers
        and config.default_provider not in config.llm_providers
    ):
        warnings.append(
            f"WARNING: default_provider '{config.default_provider}' not found in providers"
        )

    # Critical warnings that should be prominent
    for name, provider in config.llm_providers.items():
        if not provider.base_url:
            warnings.append(f"CRITICAL: Provider '{name}' has no base_url")
        if not provider.model:
            warnings.append(f"CRITICAL: Provider '{name}' has no model")
        if provider.temperature is not None and not (0 <= provider.temperature <= 2):
            warnings.append(
                f"Provider '{name}' temperature {provider.temperature} out of range [0, 2]"
            )

    if config.dream.halflife_days is not None and config.dream.halflife_days <= 0:
        warnings.append(f"Dream halflife_days must be positive, got {config.dream.halflife_days}")

    if config.backup.interval_hours < 1:
        warnings.append(f"Backup interval_hours must be >= 1, got {config.backup.interval_hours}")
    if config.backup.max_backups < 1:
        warnings.append(f"Backup max_backups must be >= 1, got {config.backup.max_backups}")

    rate_limit_pattern = re.compile(r"^\d+/(second|minute|hour|day)$")
    for name, limit in [
        ("default", config.rate_limits.default),
        ("chat", config.rate_limits.chat),
        ("extraction", config.rate_limits.extraction),
        ("upload", config.rate_limits.upload),
    ]:
        if limit and not rate_limit_pattern.match(limit):
            warnings.append(
                f"Invalid rate limit for {name}: '{limit}' (expected format: '60/minute')"
            )

    return warnings


# ---------------------------------------------------------------------------
# Config path
# ---------------------------------------------------------------------------


def get_config_path() -> Path:
    return get_data_dir() / "config.toml"


# ---------------------------------------------------------------------------
# TOML read/write
# ---------------------------------------------------------------------------


def load_config(path: Path | None = None) -> AppConfig | None:
    """Read config.toml and return AppConfig. Returns None if file missing."""
    path = path or get_config_path()
    if not path.exists():
        return None
    with open(path, "rb") as f:
        data = tomllib.load(f)

    llm_section = data.get("llm", {})
    default_provider = llm_section.get("default_provider", "ollama")

    providers: dict[str, ProviderConfig] = {}
    for name, pconf in llm_section.get("providers", {}).items():
        providers[name] = ProviderConfig(
            base_url=pconf.get("base_url", ""),
            model=pconf.get("model", ""),
            api_key=pconf.get("api_key"),
            temperature=pconf.get("temperature"),
            extra_body=pconf.get("extra_body"),
        )

    dream_section = data.get("dream", {})
    dream = DreamConfig(
        trigger_mode=dream_section.get("trigger_mode", "manual"),
        idle_minutes=dream_section.get("idle_minutes", 30),
        cron=dream_section.get("cron", "0 3 * * *"),
        halflife_days=dream_section.get("halflife_days", 180),
        outdated_threshold=dream_section.get("outdated_threshold", 0.3),
    )

    rl_section = data.get("rate_limits", {})
    rate_limits = RateLimitConfig(
        default=rl_section.get("default", "60/minute"),
        chat=rl_section.get("chat", "10/minute"),
        extraction=rl_section.get("extraction", "5/minute"),
        upload=rl_section.get("upload", "20/minute"),
    )

    ext_section = data.get("extraction", {})
    extraction = ExtractionConfig(
        default_min_confidence=ext_section.get("default_min_confidence", 0.6),
        max_evidence_per_run=ext_section.get("max_evidence_per_run", 10000),
        max_context_window=ext_section.get("max_context_window", 20),
    )

    pg_section = data.get("pagination", {})
    pagination = PaginationConfig(
        conversations_max=pg_section.get("conversations_max", 200),
        messages_max=pg_section.get("messages_max", 500),
        claims_max=pg_section.get("claims_max", 200),
        evidence_max=pg_section.get("evidence_max", 200),
    )

    sec_section = data.get("security", {})
    default_csp = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "font-src 'self'; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    )
    security = SecurityConfig(
        csp_policy=sec_section.get("csp_policy", default_csp),
        hsts_enabled=sec_section.get("hsts_enabled", False),
        x_frame_options=sec_section.get("x_frame_options", "DENY"),
    )

    bk_section = data.get("backup", {})
    backup = BackupConfig(
        enabled=bk_section.get("enabled", True),
        interval_hours=bk_section.get("interval_hours", 24),
        max_backups=bk_section.get("max_backups", 7),
    )

    config = AppConfig(
        default_provider=default_provider,
        llm_providers=providers,
        dream=dream,
        rate_limits=rate_limits,
        extraction=extraction,
        pagination=pagination,
        security=security,
        backup=backup,
    )

    warnings = validate_config(config)
    critical = [w for w in warnings if w.startswith("CRITICAL")]
    if critical:
        logger.error("Config has {} critical issues: {}", len(critical), "; ".join(critical))
    for w in warnings:
        logger.warning("Config: {}", w)

    return config


# ---------------------------------------------------------------------------
# Cached config accessor
# ---------------------------------------------------------------------------

_config_cache: AppConfig | None = None
_config_lock = threading.Lock()


def get_config() -> AppConfig:
    """Get cached config (loads once, re-loads on file change)."""
    global _config_cache
    if _config_cache is None:
        with _config_lock:
            if _config_cache is None:
                loaded = load_config()
                if loaded is None:
                    loaded = AppConfig()
                _config_cache = loaded
    return _config_cache


def invalidate_config() -> None:
    """Invalidate the cached config, forcing a reload on next access."""
    global _config_cache
    with _config_lock:
        _config_cache = None


def _config_to_dict(config: AppConfig) -> dict:
    """Convert AppConfig to a nested dict suitable for tomli_w.dumps()."""
    result: dict = {}

    # [llm]
    llm: dict = {"default_provider": config.default_provider}
    if config.llm_providers:
        providers: dict = {}
        for name, pc in config.llm_providers.items():
            p: dict = {"base_url": pc.base_url, "model": pc.model}
            if pc.api_key is not None:
                p["api_key"] = pc.api_key
            if pc.temperature is not None:
                p["temperature"] = pc.temperature
            if pc.extra_body is not None:
                p["extra_body"] = pc.extra_body
            providers[name] = p
        llm["providers"] = providers
    result["llm"] = llm

    # [dream]
    result["dream"] = {
        "trigger_mode": config.dream.trigger_mode,
        "idle_minutes": config.dream.idle_minutes,
        "cron": config.dream.cron,
        "halflife_days": config.dream.halflife_days,
        "outdated_threshold": config.dream.outdated_threshold,
    }

    # [rate_limits]
    result["rate_limits"] = {
        "default": config.rate_limits.default,
        "chat": config.rate_limits.chat,
        "extraction": config.rate_limits.extraction,
        "upload": config.rate_limits.upload,
    }

    # [extraction]
    result["extraction"] = {
        "default_min_confidence": config.extraction.default_min_confidence,
        "max_evidence_per_run": config.extraction.max_evidence_per_run,
        "max_context_window": config.extraction.max_context_window,
    }

    # [pagination]
    result["pagination"] = {
        "conversations_max": config.pagination.conversations_max,
        "messages_max": config.pagination.messages_max,
        "claims_max": config.pagination.claims_max,
        "evidence_max": config.pagination.evidence_max,
    }

    # [security]
    result["security"] = {
        "csp_policy": config.security.csp_policy,
        "hsts_enabled": config.security.hsts_enabled,
        "x_frame_options": config.security.x_frame_options,
    }

    # [backup]
    result["backup"] = {
        "enabled": config.backup.enabled,
        "interval_hours": config.backup.interval_hours,
        "max_backups": config.backup.max_backups,
    }

    return result


def _dump_toml(config: AppConfig) -> str:
    """Serialize AppConfig to TOML string using tomli_w."""
    return cast(str, tomli_w.dumps(_config_to_dict(config)))


def save_config(config: AppConfig, path: Path | None = None) -> None:
    """Write AppConfig to config.toml (with backup)."""
    path = path or get_config_path()
    warnings = validate_config(config)
    if warnings:
        logger.warning("Config has {} validation warnings", len(warnings))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_suffix(".toml.bak")
        try:
            backup.write_bytes(path.read_bytes())
        except OSError:
            logger.warning("Failed to backup config to {}", backup)
    path.write_text(_dump_toml(config), encoding="utf-8")
    invalidate_config()  # Invalidate cache so next get_config() reads fresh
    logger.info("Saved config to {}", path)


# ---------------------------------------------------------------------------
# load_llm_config — unified entry point
# ---------------------------------------------------------------------------


def load_llm_config() -> LLMConfig:
    """Load LLM configuration with caching."""
    config = get_config()
    if config is not None and config.default_provider in config.llm_providers:
        pc = config.llm_providers[config.default_provider]
        return LLMConfig(
            provider=config.default_provider,
            base_url=pc.base_url,
            model=pc.model,
            api_key=pc.api_key,
            temperature=pc.temperature,
            extra_body=pc.extra_body,
        )

    raise ValueError(
        "No config.toml found or default_provider not configured. "
        "Run 'openeternal init' to create a config file."
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def mask_api_key(key: str | None) -> str | None:
    """Mask API key for display: sk-abc...xyz → sk-***."""
    if not key:
        return None
    if len(key) <= 8:
        return "***"
    return key[:3] + "***" + key[-3:]
