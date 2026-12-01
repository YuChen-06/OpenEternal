from __future__ import annotations

import os
from pathlib import Path

from openeternal.infrastructure.verification import assert_not_canonical


def _ensure_subdir(parent: Path, *parts: str) -> Path:
    """Build a subdirectory path under *parent* and ensure it exists."""
    p = parent.joinpath(*parts)
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_data_dir() -> Path:
    """Get data directory path."""
    env = os.getenv("OPENETERNAL_DATA_DIR", "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        # Only allow paths under home directory or current directory
        home = Path.home()
        cwd = Path.cwd()
        verification_mode = os.getenv("OPENETERNAL_VERIFICATION_MODE") == "shadow"
        if not verification_mode and not (p.is_relative_to(home) or p.is_relative_to(cwd)):
            raise ValueError(f"OPENETERNAL_DATA_DIR must be under home or cwd: {env}")
    else:
        shadow_root = os.getenv("OPENETERNAL_SHADOW_ROOT", "").strip()
        if os.getenv("OPENETERNAL_VERIFICATION_MODE") == "shadow" and shadow_root:
            p = Path(shadow_root).expanduser().resolve() / "data"
        else:
            p = Path.home() / ".openeternal"

    assert_not_canonical(p)
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_db_dir() -> Path:
    """数据库目录"""
    return _ensure_subdir(get_data_dir(), "db")


def get_exports_dir() -> Path:
    """导出文件目录"""
    return _ensure_subdir(get_data_dir(), "exports")


def get_state_dir() -> Path:
    """状态文件目录"""
    return _ensure_subdir(get_data_dir(), "state")


def get_log_dir() -> Path:
    """日志文件目录"""
    return _ensure_subdir(get_data_dir(), "logs")


def get_sources_dir() -> Path:
    return _ensure_subdir(get_data_dir(), "sources")


def get_chat_sources_dir() -> Path:
    return _ensure_subdir(get_sources_dir(), "chat")


def get_wechat_chat_dir() -> Path:
    return _ensure_subdir(get_chat_sources_dir(), "wechat")


def get_sqlite_db_path(cli_db: str | None, *, create_parent: bool = True) -> Path:
    if cli_db:
        p = Path(cli_db).expanduser().resolve()
        assert_not_canonical(p)
        if create_parent:
            p.parent.mkdir(parents=True, exist_ok=True)
        return p

    env = (os.getenv("OPENETERNAL_DB_PATH") or "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        assert_not_canonical(p)
        if create_parent:
            p.parent.mkdir(parents=True, exist_ok=True)
        return p

    p = (get_db_dir() / "openeternal.db").resolve()
    assert_not_canonical(p)
    if create_parent:
        p.parent.mkdir(parents=True, exist_ok=True)
    return p


def get_qdrant_path() -> Path:
    env = (os.getenv("OPENETERNAL_QDRANT_PATH") or "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        assert_not_canonical(p)
        p.mkdir(parents=True, exist_ok=True)
        return p

    return get_vector_dir()


def get_vector_dir() -> Path:
    return _ensure_subdir(get_data_dir(), "vector")


def get_local_media_cursor_path() -> Path:
    env = (os.getenv("OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH") or "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        assert_not_canonical(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    return get_state_dir() / "local_media_cursor.json"


def get_uploads_dir() -> Path:
    """上传文件目录"""
    return _ensure_subdir(get_data_dir(), "uploads")


def get_wechat_ingest_state_path() -> Path:
    return get_state_dir() / "wechat_ingest_state.json"


def get_mcp_config_path() -> Path:
    """MCP 配置文件路径"""
    return get_data_dir() / "mcp_config.json"
