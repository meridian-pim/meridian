# Meridian 开发与运维速查

从仓库根目录运行以下命令。另见[本地开发环境](docs/07-development-setup.md)和[当前实现状态](docs/current-state.md)。

[开发目录插件](docs/developers/plugins.md) · [Plugin tutorial](docs/developers/en/plugins.md) · [运维入门](docs/operations/README.md)

## 前置

| 工具 | 说明 |
|---|---|
| [uv](https://docs.astral.sh/uv/) | Python 3.13 与依赖都由它管理；具体版本约束以项目配置和 CI 为准 |
| Docker | 实例启动与本地 PostgreSQL 都走 Compose |
| `openssl` | 生成 `APP_SECRET` |

未把 `uv` 放进 `PATH` 时，命令一般在 `$HOME/.local/bin/uv`。改代码时还需要符合 [`frontend/package.json`](frontend/package.json) `engines` 范围的 Node.js（当前为 `^22.18.0 || >=24.12.0`）。

## 配置

部署不变量（数据库、密钥、是否自动迁移、重启策略）走 `.env`，由 `src/meridian/core/config.py` 加载。
产品行为与可热重载的旋钮（对外 URL、日志、调度器时区、连接池等）走数据库，
用 `meridian config` 查看和修改，详见 [`docs/09-settings.md`](docs/09-settings.md)
与 [ADR 0007](docs/adr/0007-hot-reload-and-restart.md)。
bootstrap 变量与注释见 [`.env.example`](.env.example)。

```bash
cp .env.example .env
openssl rand -hex 32   # 填进 APP_SECRET，至少 32 个字符
```

必填：

| 变量 | 示例 | 说明 |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://meridian:meridian@localhost:5432/meridian` | 异步驱动连接串。外部 PostgreSQL 模式填生产地址；内置 PostgreSQL Compose 模式会覆盖此值 |
| `APP_SECRET` | `openssl rand -hex 32` 的输出 | 会话签名与凭证加密的派生源；过短会拒绝启动 |

启动时：缺少 `.env` / `DATABASE_URL` / `APP_SECRET`、连不上库 → 进程退出（不会自动 `CREATE DATABASE`）。空库会建表。库不完整（部分表或 revision 对不上）→ 拒绝启动。已有库落后 head 时默认退出，请 `meridian migrate`；仅当 `AUTO_MIGRATE=true` 才自动升级。

对外地址现在是注册表键 `server.base_url`（默认 `http://localhost:8000`），
不是 `.env`。本地建议把启动期日志改成 console，更好读：

```env
LOG_FORMAT=console
```

`LOG_FORMAT` / `LOG_LEVEL` 只覆盖**连库之前**的启动期日志；运行时用
`meridian config set logging.format console`。MCP 鉴权走
`meridian mcp-token issue`（哈希 token 表），用注册表 `mcp.enabled`
开关路由；不再使用环境变量 `MCP_SECRET`。

开发库账号与 `docker-compose.dev.yml` 一致：用户 / 密码 / 库名都是 `meridian`。端口只绑 `127.0.0.1:5432`。

## 启动

首次使用发布镜像或从源码构建见[快速部署](README.zh-CN.md#快速部署)。数据库部署选项、初始化、升级和恢复步骤见[部署与运维](docs/deployment-operations.md)。热重载（`make dev`）是改代码用的，不是实例启动。

```bash
cp .env.example .env
openssl rand -hex 32   # 填进 APP_SECRET

# 本地开发：开发库 + 本机构建的应用（空库会建表）
make start
# 等价于：
# docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local.yml up --build
```

生产推荐 Compose 管理 PostgreSQL：设置 `APP_SECRET` 和 `POSTGRES_PASSWORD` 后，默认使用候选版 `v1.10.0-rc.1`。可用 `MERIDIAN_IMAGE` 覆盖镜像地址。

```bash
docker compose -f docker-compose.yml -f docker-compose.postgres.yml pull
docker compose -f docker-compose.yml -f docker-compose.postgres.yml up -d --no-build
```

已有 PostgreSQL 的环境继续只用基础 `docker-compose.yml`，并在 `.env` 中设置真实 `DATABASE_URL`：

```bash
docker compose pull
docker compose up -d --no-build
```

打开 http://127.0.0.1:8000/ ，还没有用户时会进入 `/setup` 创建第一个管理员（默认日历 / 通讯录 / Highlights 一并创建）。日历客户端另外需要应用密码：

```bash
uv run meridian create-dav-password --username YOUR_USER
```

探测：

```bash
curl -s http://127.0.0.1:8000/health   # {"status":"ok"}
curl -s http://127.0.0.1:8000/ready    # 数据库可达时 200；含 pending_restart
```

脚本或无浏览器环境仍可用 CLI 建用户（与向导二选一，不要再造一个默认账号）：

```bash
uv run meridian create-user --username loong --admin
```

可选演示数据（仅用于隔离的本地开发或测试数据库；不要在生产实例运行，数据内容见 `scripts/seed.py`）。默认关闭；运行前在本地 `.env` 显式设置 `MERIDIAN_DEMO_SEED_ENABLED=true`，并为 `MERIDIAN_DEMO_SEED_PASSWORD` 提供至少 12 个字符的自定义口令。脚本只会新建非管理员 `seed` 账号，若该用户名已存在便停止，不会复用或改写已有账号：

```bash
make seed
```

改代码（后端 8000 热重载 + Vite 5173）：

```bash
uv sync
cd frontend && npm install   # 或 make install
make db-up                   # 只要开发库，不要整套应用容器
make migrate                 # 若库还是空的，make start / 进程启动也会建表
make dev
```

投影与 `raw_data` 不一致时：

```bash
uv run meridian reindex
```

运行时配置（产品旋钮，不必重启）：

```bash
uv run meridian config list
uv run meridian config get KEY
uv run meridian config set KEY VALUE [--apply]
uv run meridian config unset KEY
```

## 测试

集成测试会在同一 PostgreSQL 实例上自动创建 `meridian_test`（以及迁移往返用的 `meridian_migrate_test`、启动预检用的 `meridian_bootstrap_test`、首次向导用的 `meridian_setup_test`），不会写进开发库 `meridian`。

```bash
make test-unit          # 单元测试，不需要数据库
make test-integration   # 集成测试，需要 make db-up
make test               # 全部
make check              # ruff + mypy + 全部测试，提交前跑这个
make cov-check          # 覆盖率：formats/ ≥ 90%，domain/resources ≥ 85%
```

只跑某一层：

```bash
uv run pytest -m unit
uv run pytest -m integration
uv run pytest -m dav          # 或 make test-dav
```

## 常用命令

```text
make help              列出 Makefile 目标
make start             一键启动（本地 PostgreSQL + 应用容器）
make db-up / db-down   启停本地 PostgreSQL（改代码 / 跑测试用）
make db-reset          删卷重建并 migrate（会丢数据）
make fmt               ruff 格式化
make lint / types      静态检查
```

CLI：`uv run meridian --help`。运行时配置：`uv run meridian config list`。
任务队列：`uv run meridian jobs list`；进程与探针：`uv run meridian status`。

## 文档

| 文档 | 内容 |
|---|---|
| [用户文档](docs/public/README.md) | 面向部署者和用户的产品介绍、快速部署、客户端配置及常见问题 |
| [最终发布验收清单](docs/public/release-checklist.md) | 公开发布前的代码、许可证、CI、迁移、恢复和部署验收 |
| [docs/00-product.md](docs/00-product.md) | 产品定义与总计划书 |
| [docs/current-state.md](docs/current-state.md) | 当前实现、边界与待验证事项 |
| [docs/README.md](docs/README.md) | 工程文档索引 |
| [docs/known-issues.md](docs/known-issues.md) | 后续代码与架构审查事项 |
| [docs/07-development-setup.md](docs/07-development-setup.md) | 更细的本地开发说明 |
| [docs/08-roadmap.md](docs/08-roadmap.md) | 阶段与里程碑 |
| [docs/09-settings.md](docs/09-settings.md) | 运行时配置清单（`meridian config`） |
| [docs/10-jobs.md](docs/10-jobs.md) | 后台任务（队列、worker、CLI、重启） |
| [docs/11-ui-design.md](docs/11-ui-design.md) | Web UI 设计 token 与交互契约 |
| [docs/12-widget-ui.md](docs/12-widget-ui.md) | `/widget` 今日看板 UI 契约 |
| [docs/plan/](docs/plan/) | 当前执行计划，仅 Phase 11 |
| [docs/archive/](docs/archive/) | 已完成计划与工程历史 |
