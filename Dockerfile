# Keep base references on upstream multi-platform index digests.
FROM node:24.22.3-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS web-build
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --engine-strict
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/public/ ./public/
COPY web/src/ ./src/
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS python-base

FROM python-base AS python-build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
RUN uv sync --locked --no-dev --no-install-project --extra web --extra mcp
COPY src/openeternal/ src/openeternal/
COPY web/__init__.py web/__init__.py
COPY web/server/ web/server/
COPY docs/sops/claim-traceability.md docs/sops/db-safety.md docs/sops/wechat-daily-sync.md docs/sops/
COPY --from=web-build /build/web/dist web/dist
RUN uv sync --locked --no-dev --no-editable --extra web --extra mcp

FROM python-base AS runtime
RUN groupadd --gid 10001 openeternal \
    && useradd --create-home --uid 10001 --gid 10001 openeternal \
    && install -d -m 0700 -o openeternal -g openeternal /home/openeternal/.openeternal \
    && install -m 0600 -o openeternal -g openeternal /dev/null /home/openeternal/.openeternal/.volume
COPY --from=python-build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    HOME=/home/openeternal \
    OPENETERNAL_DATA_DIR=/home/openeternal/.openeternal \
    PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /home/openeternal
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import json, urllib.request; assert json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2))['database']"]
CMD ["openeternal", "serve", "--host", "0.0.0.0", "--port", "8000"]
