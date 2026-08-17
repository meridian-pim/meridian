# Meridian

自托管个人信息管理服务器：日历、待办、联系人共用同一领域层，对外计划提供 CalDAV / CardDAV / REST / MCP / Web UI。原始 iCalendar / vCard 是权威数据，结构化列只是可重建的投影。第一版按单用户做完；`/app` 与 `/admin` 只是界面分区。

产品定义与总计划书在 [`docs/00-product.md`](docs/00-product.md)。工程文档索引在 [`docs/README.md`](docs/README.md)。

## 当前进度

**Phase 3 代码已完成**（CardDAV）。`/dav/` 与 `/compat/` 可同步日历与通讯录：发现、增删改查、`sync-collection`、`calendar-query` / `addressbook-query`。1.6 / 3.7 真机联调与 2.8 观察一周仍待人工。前端脚手架在 `frontend/`，业务页仍是占位。

现在能用的：

| 能力 | 说明 |
|---|---|
| 数据库迁移 | Alembic `0001`–`0009`，`make migrate` |
| HTTP | `GET /health`、`GET /ready`（检查数据库） |
| CalDAV | `/.well-known/caldav` → `/dav/`；另有 `/compat/`。PROPFIND / PUT / DELETE / REPORT（含 sync-collection） |
| CardDAV | `/.well-known/carddav` → `/dav/`。`/dav/addressbooks/{user}/` 与 `/compat/addressbooks/`。PUT `.vcf` 时头像可能很大，`DAV_MAX_RESOURCE_SIZE` 默认 10 MiB，不要设太小 |
| 后台任务 | `SCHEDULER_ENABLED=true` 时滚动 occurrence 窗口并清理 tombstone |
| 备份 / 导入 | `make backup`；`uv run python scripts/import_ics.py --username USER --collection calendar file.ics` |
| CLI | `serve` / `migrate` / `reindex` / `create-user` / `create-dav-password` |
| 写入管线 | 创建用户与默认集合、PUT 资源、历史版本、删除/恢复、从 `raw_data` 重建投影 |
| 演示数据 | `make seed` |
| 测试 | 单元 + 集成 + `tests/dav`（需要 PostgreSQL） |

下一步是 [Phase 1.6 / 3.7 真机联调](docs/plan/phase-03-carddav.md)、把日历与联系人迁过来自用，或 [Phase 4A：配置注册表](docs/plan/phase-04a-settings-registry.md)。阶段总览见 [`docs/08-roadmap.md`](docs/08-roadmap.md)。

## 前置

| 工具 | 说明 |
|---|---|
| [uv](https://docs.astral.sh/uv/) ≥ 0.12 | Python 3.13 与依赖都由它管理，不必事先装 Python |
| Docker | 本地 PostgreSQL 用 `docker-compose.dev.yml` |
| `openssl` | 生成 `APP_SECRET` |

未把 `uv` 放进 `PATH` 时，命令一般在 `$HOME/.local/bin/uv`。

## 配置

全部配置只走环境变量，由 `src/meridian/core/config.py` 加载。完整列表与注释见 [`.env.example`](.env.example)。

```bash
cp .env.example .env
openssl rand -hex 32   # 填进 APP_SECRET，至少 32 个字符
```

必填：

| 变量 | 示例 | 说明 |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://meridian:meridian@localhost:5432/meridian` | 异步驱动连接串 |
| `APP_SECRET` | `openssl rand -hex 32` 的输出 | 会话签名与凭证加密的派生源；过短会拒绝启动 |
| `BASE_URL` | `http://localhost:8000` | 对外访问地址，不要末尾斜杠 |

本地建议再改两项，日志更好读、MCP 路由尚未实现：

```env
LOG_FORMAT=console
MCP_SECRET=
```

`MCP_SECRET` 留空会关闭 MCP（即使 `MCP_ENABLED=true`）。非空时必须至少 32 个字符。

开发库账号与 `docker-compose.dev.yml` 一致：用户 / 密码 / 库名都是 `meridian`。端口只绑 `127.0.0.1:5432`。

## 启动

```bash
# 1. 依赖（按 .python-version 安装 Python 3.13 并创建 .venv）
uv sync

# 2. 本地 PostgreSQL
make db-up

# 3. 建表
make migrate          # 或：uv run meridian migrate

# 4. 第一个用户（会创建默认 calendar / contacts 集合）
uv run meridian create-user --username loong --admin
uv run meridian create-dav-password --username loong   # 日历客户端用的应用密码

# 5. 启动 HTTP（默认 127.0.0.1:8000）
uv run meridian serve --reload
# 或：make dev-api
```

探测：

```bash
curl -s http://127.0.0.1:8000/health   # {"status":"ok"}
curl -s http://127.0.0.1:8000/ready    # 数据库可达时 200
```

可选演示数据（用户 `seed` / 密码 `seed-password`，含一条带 RRULE 的事件、展开 occurrence、写入历史、删除再恢复）：

```bash
make seed
```

投影与 `raw_data` 不一致时：

```bash
uv run meridian reindex
```

跑 CalDAV 不需要前端。要看 Vue 脚手架时：`cd frontend && npm install`，再 `make dev-web`（Vite 5173）。`make install` / `make dev` 会同时装并启动前后端。

## 测试

集成测试会在同一 PostgreSQL 实例上自动创建 `meridian_test`（以及迁移往返用的 `meridian_migrate_test`），不会写进开发库 `meridian`。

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
make db-up / db-down   启停本地 PostgreSQL
make db-reset          删卷重建并 migrate（会丢数据）
make fmt               ruff 格式化
make lint / types      静态检查
```

CLI：`uv run meridian --help`。

## 文档

| 文档 | 内容 |
|---|---|
| [docs/00-product.md](docs/00-product.md) | 产品定义与总计划书 |
| [docs/README.md](docs/README.md) | 工程文档索引 |
| [docs/07-development-setup.md](docs/07-development-setup.md) | 更细的本地开发说明 |
| [docs/08-roadmap.md](docs/08-roadmap.md) | 阶段与里程碑 |
| [docs/plan/](docs/plan/) | 每个阶段的任务清单 |
