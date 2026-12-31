# 07 · 本地开发环境

最短路径（配置、启动、测试）见仓库根目录 [开发与运维速查](../DEVELOPMENT.md)。本文补充端口、代理、DAV 客户端与常见问题。

**实例启动**走 Compose（`make start`，生产部署见[快速部署](public/quick-start.md)）。
**改代码**才用 `make dev`（uvicorn `--reload` + Vite）。两者不要混：`make dev` 不是新实例的一键安装。

跑 CalDAV 协议不需要 Node；Web UI 已在 `frontend/`，生产由 FastAPI 挂载构建产物。

## 1. 前置要求

| 工具 | 版本 | 说明 |
|---|---|---|
| uv | ≥ 0.12 | Python 依赖与虚拟环境管理，Python 解释器本身也由它安装 |
| Node.js | `^22.18.0 || >=24.12.0` | 前端构建与 `make dev`；以 `frontend/package.json` 的 `engines` 为准 |
| Docker | 任意近期版本 | 实例启动、本地 PostgreSQL、镜像构建 |
| PostgreSQL | ≥ 15 | 本地可用 Compose 起，生产用服务器现有实例 |

Python 3.13 不需要手动安装，`uv sync` 会按 `.python-version` 自动下载。

## 2. 首次配置

```bash
cp .env.example .env
# 至少填写 APP_SECRET（openssl rand -hex 32）
# DATABASE_URL 默认指向本机 5432；make start 会在容器内改成 postgres 主机名
# 需要页面角标时加 DEV_WATERMARK=true（重启后所有 SPA 右下角显示版本/主机）
```

### 2.1 当实例用（推荐）

```bash
make start
# docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up --build
```

空库会在进程启动时 `alembic upgrade head`。打开 http://127.0.0.1:8000/ ，没有用户则进入 `/setup` 创建第一个管理员（默认日历 / 通讯录 / Highlights 一并创建）。不必先跑 `create-user`。`make seed` 仍是演示数据，不要当成新实例默认账号。

生产（已有 PostgreSQL）：`.env` 填真实 `DATABASE_URL`，只用 `docker-compose.yml`，依次执行 `docker compose pull` 和 `docker compose up -d --no-build`。

### 2.2 改代码用

```bash
uv sync
cd frontend && npm install   # 或 make install
make db-up
make migrate                 # 空库上，后端启动预检也会建表
make dev                     # 后端 8000 热重载 + 前端 5173
```

无浏览器时仍可用 CLI：`uv run meridian create-user --username loong --admin`。日历客户端另需 `uv run meridian create-dav-password --username loong`。

## 3. 日常命令

`Makefile` 是唯一入口，避免记参数：

```bash
make help          # 列出全部目标

make start         # Compose：本地库 + 应用（实例启动）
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
前端  http://localhost:5173   （Vite dev server，仅 make dev）
```

Vite 配置把以下前缀代理到后端，因此开发时前端可以直接用同源路径：

```text
/api  →  localhost:8000
/dav  →  localhost:8000
/mcp  →  localhost:8000
```

`make build-web` 会把产物写到 `src/meridian/web/dist`。生产由 FastAPI 挂载：`/` 302 到 `/app/`，`/app` `/admin` `/widget` 做前缀 SPA fallback（`index.html` `Cache-Control: no-cache`），`/login` `/setup` `/forbidden` 是精确路径的 `index.html`，哈希资源在 `/assets` 上长期不可变缓存（自托管 Vditor 在 `/assets/vditor/dist/`）。开发期 `dist/` 不存在，后端跳过挂载，仍用 Vite（5173）中间件提供同一路径。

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
| 进程立刻退出，提示缺少 DATABASE_URL / APP_SECRET | 未配置 `.env` | `cp .env.example .env` 并填写 `APP_SECRET` |
| `network ... not found` 起不来应用容器 | `make db-reset` 删了网络，旧的 `meridian` 容器还挂着 | 已处理：`make start` 会重建容器；或 `docker rm -f meridian` 后再启动 |
| 进程退出：无法连接数据库 | DSN 指向的库不存在或认证失败 | 检查 `DATABASE_URL`；Compose 内容器必须用主机名 `postgres` 而不是 `localhost`。不会自动建库 |
| 进程退出：数据库不完整 | 有部分表或 Alembic revision 对不上 | 不要手工修表；换空库或从备份恢复 |
| 进程退出：数据库落后于当前版本 | `current != head` 且 `AUTO_MIGRATE=false` | `meridian migrate`，或设 `AUTO_MIGRATE=true` |
| Alembic 报 `Target database is not up to date` | 有未应用的迁移 | `make migrate` |
| 打开站点一直停在 `/setup` | 库里还没有未软删用户 | 完成向导，或 `meridian create-user --admin` |
| 集成测试全部失败 | 本地 PostgreSQL 未启动或缺扩展 | `make db-up`，扩展由迁移创建 |
| Apple 添加账户后日历为空 | PROPFIND 响应缺属性或 `OPTIONS` 的 `DAV` 头不全 | 抓包对比 `tests/fixtures/dav_requests/` |
| 全天事件差一天 | `DTEND` 排他语义处理错误 | 见 `05-core-mechanisms.md` 第 3 节 |
| Web UI 与客户端显示不一致 | 投影漂移 | `uv run meridian reindex` |

## 接入网页离线访问

生产构建用 [Vite 插件](../frontend/vite-offline.ts)收集入口和懒加载资源。本地验收用后端托管构建产物，在独立测试库运行 `E2E_OFFLINE_PRODUCTION=1` 的 [Chromium 用例](../frontend/e2e/offline.spec.ts)。开发服务器不生成页面缓存。

本人会话下可完整下载的无参数目录，在 [offlineResources.ts](../frontend/src/lib/offlineResources.ts) 添加一条 `directory<Item>('/path')`。下载和离线读取共用声明。只登记允许保存在本机的字段，禁止加入凭据、管理接口和插件授权。分页、详情和时间窗需要在 [下载](../frontend/src/lib/offlineDownload.ts)及[读取](../frontend/src/lib/offlineRead.ts)中核对权限和覆盖范围。缓存未命中时不要返回空列表冒充完整结果。

写操作走 [API 客户端](../frontend/src/api/client.ts)，控件绑定 [readOnly](../frontend/src/lib/offlineAccess.ts)，在拖放、乐观更新和快捷键入口同步检查。只读 POST 需显式核对路径和语义。不要在恢复联网时重放写操作。
