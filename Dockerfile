# syntax=docker/dockerfile:1

# ---------------------------------------------------------------------------
# Stage 1 — 前端构建
# ---------------------------------------------------------------------------
FROM node:22-alpine AS frontend

WORKDIR /build

COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci

COPY frontend/ ./
# vite.config.ts 的 outDir 指向仓库内的 src/meridian/web/dist，
# 在容器里改为构建到 /build/dist，由下一阶段复制。
RUN npm run build -- --outDir dist --emptyOutDir


# ---------------------------------------------------------------------------
# Stage 2 — Python 依赖
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS deps

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# 先只装依赖，让这一层能被缓存
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-install-project --no-dev

COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev


# ---------------------------------------------------------------------------
# Stage 3 — 运行时
# ---------------------------------------------------------------------------
FROM python:3.13-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 1001 meridian \
 && useradd --system --uid 1001 --gid meridian --no-create-home meridian

WORKDIR /app

COPY --from=deps --chown=meridian:meridian /app/.venv /app/.venv
COPY --from=deps --chown=meridian:meridian /app/src /app/src
COPY --chown=meridian:meridian alembic.ini ./
COPY --from=frontend --chown=meridian:meridian /build/dist /app/src/meridian/web/dist

USER meridian

EXPOSE 8000

# 单 worker：应用内含 APScheduler，多 worker 会重复执行后台任务。
# --forwarded-allow-ips *：宿主机 Caddy 经端口映射进来时，容器内源地址是
# docker bridge 而非 127.0.0.1。compose 必须只绑 127.0.0.1:8000，不要把
# 应用端口暴露到公网，否则客户端可伪造成 https。
CMD ["uvicorn", "meridian.main:create_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
