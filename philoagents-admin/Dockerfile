FROM node:22-alpine AS web
WORKDIR /source/philoagents-admin/web
COPY philoagents-admin/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY philoagents-admin/web/ ./
COPY philoagents-ui/public/assets/portraits/ /source/philoagents-ui/public/assets/portraits/
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.10.10 /uv /usr/local/bin/uv
COPY philoagents-admin/pyproject.toml philoagents-admin/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY philoagents-api/src/philoagents/infrastructure/trial_stats.py shared/
COPY philoagents-admin/src/philoagents_admin/ philoagents_admin/
COPY --from=web /source/philoagents-admin/web/dist/ static/
ENV PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
CMD ["/app/.venv/bin/uvicorn","philoagents_admin.app:create_app","--factory","--host","0.0.0.0","--port","8766","--no-access-log","--no-proxy-headers","--no-server-header","--limit-concurrency","32"]
