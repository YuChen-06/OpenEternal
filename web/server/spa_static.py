from __future__ import annotations

from pathlib import PurePosixPath

from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import Scope

_SPA_ROUTE_ROOTS = {
    "",
    "chat",
    "claims",
    "evidence",
    "extract",
    "graph",
    "logs",
    "person",
    "persons",
    "query",
    "settings",
}


class SPAStaticFiles(StaticFiles):
    """Serve index.html for client-side routes while preserving real 404s."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        # Starlette's root Mount hands Windows paths to this method using the
        # native separator (for example ``person\\Alice``).  Normalize only
        # route classification; keep original *path* for StaticFiles lookup.
        normalized = path.replace("\\", "/").lstrip("/")
        request_path = str(scope.get("path", "")).replace("\\", "/").lstrip("/")
        is_api_path = normalized.startswith("api/") or request_path.startswith("api/")
        route = PurePosixPath(normalized)
        route_root = route.parts[0] if route.parts else ""
        is_spa_route = route_root in _SPA_ROUTE_ROOTS
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if (
                exc.status_code == 404
                and not is_api_path
                and not route.suffix
                and is_spa_route
            ):
                return await super().get_response("index.html", scope)
            raise
        if (
            response.status_code == 404
            and not is_api_path
            and not route.suffix
            and is_spa_route
        ):
            return await super().get_response("index.html", scope)
        return response
