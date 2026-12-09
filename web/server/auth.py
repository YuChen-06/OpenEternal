"""API authentication middleware.

Reads OPENETERNAL_API_KEY from env; generates a random key on first run.
General API auth can be bypassed in development. File routes always require a key.
"""

from __future__ import annotations

import os
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from loguru import logger

from web.server.deps import _is_dev_mode

_bearer_scheme = HTTPBearer(auto_error=False)


def _resolve_api_key() -> str:
    """Return the API key from env, or generate and persist a random one."""
    key = os.getenv("OPENETERNAL_API_KEY", "").strip()
    if key:
        return key

    # Generate a random key for this session and warn
    generated = secrets.token_urlsafe(32)
    logger.warning(
        "OPENETERNAL_API_KEY not set — generated ephemeral key for this session. "
        "Set the env var for stable authentication."
    )
    # Store in env so subsequent calls in the same process return the same key
    os.environ["OPENETERNAL_API_KEY"] = generated
    return generated


_API_KEY: str | None = None


def get_api_key() -> str:
    global _API_KEY
    if _API_KEY is None:
        _API_KEY = _resolve_api_key()
    return _API_KEY


async def require_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """FastAPI dependency: validate Bearer token against the configured API key.

    Skips auth in development mode.
    Raises 401 on missing/invalid token in production.
    """
    if _is_dev_mode():
        logger.warning(
            "Authentication disabled (OPENETERNAL_ENV=development). "
            "Do NOT use in production."
        )
        return

    await require_bearer_auth(credentials)


async def require_bearer_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Require a valid Bearer token in every environment."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization scheme must be Bearer",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not secrets.compare_digest(credentials.credentials.encode(), get_api_key().encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
