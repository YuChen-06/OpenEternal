FROM node:24-slim AS web-build
WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --engine-strict
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY . .
COPY --from=web-build /build/web/dist /app/web/dist
RUN pip install --no-cache-dir ".[web,mcp]"
EXPOSE 8000
CMD ["openeternal", "serve", "--host", "0.0.0.0", "--port", "8000"]
