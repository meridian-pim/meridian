# syntax=docker/dockerfile:1

# GitHub Actions 用摘要固定各阶段镜像。本地默认使用官方名，
# 若 Docker daemon 配了 registry-mirrors（如 docker.1ms.run）同样走加速。
ARG NODE_IMAGE=node:22-bookworm-slim
ARG PYTHON_IMAGE=python:3.13-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.12.10
FROM ${UV_IMAGE} AS uvbin

# ---------------------------------------------------------------------------
# Stage 1 — 前端构建
# ---------------------------------------------------------------------------
# 不用 alpine：Vite 8 / rolldown 依赖 `@rolldown/binding-linux-x64-*` 这类
# optional native 包。npm ci 在 musl 上常触发 npm#4828，绑定没装上仍报成功，
# 下一层 `vite build` 才炸。glibc 与本机 / CI（ubuntu）一致。
FROM ${NODE_IMAGE} AS frontend

ARG NPM_CONFIG_REGISTRY=https://registry.npmmirror.com
ENV NPM_CONFIG_REGISTRY=${NPM_CONFIG_REGISTRY}

WORKDIR /build

COPY frontend/package.json frontend/package-lock.json* ./
# 探测绑在同一层：optional 安装失败时 npm ci 仍会成功，单独缓存会让 vite 必挂。
RUN npm ci --replace-registry-host=registry.npmmirror.com && node --input-type=module -e "await import('rolldown')"

COPY frontend/ ./
COPY THIRD-PARTY-NOTICES.md ./THIRD-PARTY-NOTICES.md
# vite.config.ts 的 outDir 指向仓库内的 src/meridian/web/dist，
# 在容器里改为构建到 /build/dist，由下一阶段复制。
#
# 直接调 vite，不走 `npm run build`：那个脚本是 `run-p typecheck "build-only {@}"`，
# 经 npm 与 run-p 两层转发后 `--outDir dist` 会塌成位置参数，实际执行成
# `vite build dist`，于是 rolldown 去找 dist/index.html 当入口并报 UNRESOLVED_ENTRY。
# 类型检查由 CI 的 frontend 任务负责，镜像里不必再跑一遍。
RUN npx vite build --outDir dist --emptyOutDir


# ---------------------------------------------------------------------------
# Stage 2 — Python 依赖
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS deps

ARG UV_DEFAULT_INDEX=https://pypi.tuna.tsinghua.edu.cn/simple

COPY --from=uvbin /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_DEFAULT_INDEX=${UV_DEFAULT_INDEX}

WORKDIR /app

# 先只装依赖，让这一层能被缓存
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

COPY pyproject.toml uv.lock README.md LICENSE NOTICE THIRD-PARTY-NOTICES.md ./
COPY docs/release/dependency-license-audit.md docs/release/python-dependency-licenses.json /app/share/licenses/
COPY src/ ./src/

# 版本戳。构建方传入，例如：
#   docker build \
#     --build-arg VERSION="$(git describe --tags --abbrev=0 2>/dev/null || echo dev)" \
#     --build-arg COMMIT_ID="$(git rev-parse HEAD)" \
#     --build-arg COMMIT_OFFSET=0 \
#     --build-arg GIT_COMMIT="$(git rev-parse HEAD)" \
#     --build-arg BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)" .
# 不传则字面量为 None；镜像内无 .git，运行时回落为 version=dev。
ARG VERSION=""
ARG COMMIT_ID=""
ARG COMMIT_OFFSET=""
ARG GIT_COMMIT=""
ARG BUILD_TIME=""

# 生成字面量而不是运行时读环境变量：镜像里没有 git，且版本戳不该能在运行时被改。
# tr 过滤掉引号、反斜杠、换行等一切可能破坏该模块语法的字符。
RUN set -eu; \
    safe() { printf '%s' "$1" | tr -cd 'A-Za-z0-9.:+_-'; }; \
    lit() { v="$(safe "$1")"; if [ -n "$v" ]; then printf '"%s"' "$v"; else printf 'None'; fi; }; \
    intlit() { v="$(printf '%s' "$1" | tr -cd '0-9')"; if [ -n "$v" ]; then printf '%s' "$v"; else printf 'None'; fi; }; \
    commit="$(safe "${COMMIT_ID:-$GIT_COMMIT}")"; \
    { \
      echo '"""构建阶段生成的版本戳，勿手改。见 Dockerfile 的 VERSION / COMMIT_*。"""'; \
      echo ''; \
      echo 'from __future__ import annotations'; \
      echo ''; \
      echo "VERSION: str | None = $(lit "$VERSION")"; \
      echo "COMMIT_ID: str | None = $(if [ -n "$commit" ]; then printf '"%s"' "$commit"; else printf 'None'; fi)"; \
      echo "COMMIT_OFFSET: int | None = $(intlit "$COMMIT_OFFSET")"; \
      echo "GIT_COMMIT: str | None = $(if [ -n "$commit" ]; then printf '"%s"' "$commit"; else printf 'None'; fi)"; \
      echo "BUILD_TIME: str | None = $(lit "$BUILD_TIME")"; \
    } > src/meridian/domain/app_settings/build_info.py

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev


# ---------------------------------------------------------------------------
# Stage 3 — 运行时
# ---------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 1001 meridian \
 && useradd --system --uid 1001 --gid meridian --no-create-home meridian

WORKDIR /app

COPY --from=deps --chown=meridian:meridian /app/.venv /app/.venv
COPY --from=deps --chown=meridian:meridian /app/src /app/src
COPY --from=deps --chown=meridian:meridian /app/share/licenses /app/share/licenses
COPY --from=deps --chown=meridian:meridian /app/LICENSE /app/LICENSE
COPY --from=deps --chown=meridian:meridian /app/NOTICE /app/NOTICE
COPY --from=deps --chown=meridian:meridian /app/THIRD-PARTY-NOTICES.md /app/THIRD-PARTY-NOTICES.md
COPY --chown=meridian:meridian alembic.ini ./
# 与 meridian.web.static.DEFAULT_DIST_DIR（包内 web/dist）对齐。
# 本镜像 uv sync 是 editable 安装，运行时从 /app/src 加载包。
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
