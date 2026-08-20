# 07 · 本地开发环境

最短路径（配置、启动、测试）见仓库根目录 [`README.md`](../README.md)。本文补充端口、代理、DAV 客户端与常见问题。跑 CalDAV 协议不需要 Node；前端脚手架已在 `frontend/`，`make dev-web` 可选。

## 1. 前置要求

| 工具 | 版本 | 说明 |
|---|---|---|
| uv | ≥ 0.12 | Python 依赖与虚拟环境管理，Python 解释器本身也由它安装 |
| Node.js | ≥ 20 | 前端构建 |
| Docker | 任意近期版本 | 本地 PostgreSQL、镜像构建 |
| PostgreSQL | ≥ 15 | 本地可用 Docker 起，生产用服务器现有实例 |

Python 3.13 不需要手动安装，`uv sync` 会按 `.python-version` 自动下载。

## 2. 首次配置

```bash
# 1. Python 依赖（自动创建 .venv）
uv sync

# 2. 环境变量
cp .env.example .env
# 至少填写 DATABASE_URL 与 APP_SECRET
#   openssl rand -hex 32   →  APP_SECRET

# 3. 本地 PostgreSQL（若不想用宿主机已有实例）
docker compose -f docker-compose.dev.yml up -d

# 4. 建表
uv run alembic upgrade head

# 5. 创建第一个用户
uv run meridian create-user --username loong --admin

# 6. 前端依赖（Phase 8 之前可跳过）
# cd frontend && npm install
```

## 3. 日常命令

`Makefile` 是唯一入口，避免记参数：

```bash
make help          # 列出全部目标

make install       # uv sync + npm install
make dev           # 后端 (8000, reload) + 前端 dev server (5173) 并行
make dev-api       # 只起后端
make dev-web       # 只起前端

make db-up         # 起本地 PostgreSQL
make db-down       # 停
make db-reset      # 删库重建 + upgrade head
make migrate       # alembic upgrade head
make revision m="add xxx"   # 生成迁移

make test          # 全部测试
make test-unit     # 只跑 unit（无需数据库，秒级）
make test-dav      # 只跑 DAV 协议测试
make cov           # 覆盖率报告

make lint          # ruff check + format --check
make fmt           # ruff format + ruff check --fix
make types         # mypy
make check         # lint + types + test，提交前跑这个

make build-web     # 前端构建到 src/meridian/web/dist
make docker        # 构建生产镜像
```

## 4. 端口与代理

```text
后端  http://localhost:8000
前端  http://localhost:5173   （Vite dev server）
```

Vite 配置把以下前缀代理到后端，因此开发时前端可以直接用同源路径：

```text
/api  →  localhost:8000
/dav  →  localhost:8000
/mcp  →  localhost:8000
```

`make build-web` 会把产物写到 `src/meridian/web/dist`。生产由 FastAPI 挂载：`/` 302 到 `/app/`，`/app` `/admin` `/widget` 做 SPA fallback（`index.html` `Cache-Control: no-cache`），哈希资源在 `/assets` 上长期不可变缓存。开发期 `dist/` 不存在，后端跳过挂载，仍用 Vite（5173）。

## 5. 用真实客户端测试 DAV

DAV 客户端（尤其 Apple）在很多场景下要求 HTTPS。本地测试两种方案：

**方案 A：Tailscale / 局域网 + Caddy 自动证书**（推荐）

```bash
# deploy/caddy/Caddyfile 提供了样例，含 /.well-known 重定向
caddy run --config deploy/caddy/Caddyfile
```

**方案 B：先用命令行客户端**

Apple 真机之前，先用工具验证协议层：

```bash
# OPTIONS：检查 DAV 头
curl -i -u loong:APP_PASSWORD -X OPTIONS http://localhost:8000/dav/

# PROPFIND：current-user-principal
curl -i -u loong:APP_PASSWORD -X PROPFIND http://localhost:8000/dav/ \
  -H 'Depth: 0' -H 'Content-Type: application/xml' \
  --data '<?xml version="1.0"?><D:propfind xmlns:D="DAV:"><D:prop><D:current-user-principal/></D:prop></D:propfind>'
```

## 6. 抓取真机请求

Apple 兼容性问题基本只能靠看真实请求解决。开发期在配置注册表打开
``dav.debug_log``（管理端配置页或 ``uv run meridian config set dav.debug_log true``）。
请求与响应体会写入 ``dav_request_log``（单边上限 64 KiB，超长追加
``\n[truncated]``），可在 ``/admin/debug`` 查看。**生产必须关闭** ——
请求体里含日程与联系人全文。确认无误后把关键样本存进
`tests/fixtures/dav_requests/` 并写回归测试。

## 7. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| `uv run` 报找不到 meridian | 未 `uv sync`，或 `src` 布局未安装 | `uv sync --reinstall-package meridian` |
| Alembic 报 `Target database is not up to date` | 有未应用的迁移 | `make migrate` |
| 集成测试全部失败 | 本地 PostgreSQL 未启动或缺扩展 | `make db-up`，扩展由迁移创建 |
| Apple 添加账户后日历为空 | PROPFIND 响应缺属性或 `OPTIONS` 的 `DAV` 头不全 | 抓包对比 `tests/fixtures/dav_requests/` |
| 全天事件差一天 | `DTEND` 排他语义处理错误 | 见 `05-core-mechanisms.md` 第 3 节 |
| Web UI 与客户端显示不一致 | 投影漂移 | `uv run meridian reindex` |
