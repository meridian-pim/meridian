# 03 · jobs / REST / MCP 挂上插件

状态：已完成

范围：**大**（调度器今天按 `JobSettings` 字段硬取 cron；插件 jobs 必须改这条路径）。本批 2 条。

主要文件：`src/meridian/main.py`、`src/meridian/jobs/scheduler.py`、`src/meridian/jobs/settings.py`、`src/meridian/domain/jobs/schedule.py`、`src/meridian/jobs/handlers.py`、`src/meridian/mcp/server.py`、`src/meridian/mcp/tools/__init__.py`、`src/meridian/plugins/context.py`（只补挂载，不改 loader 发现逻辑）。

不要顺手改：[02](02-plugin-settings.md) 的表、[04](04-host-sdk.md)、[05](05-search-live.md)、一等 job 名称与 handler 实现、MCP 一等 26 个工具的命名。

## 怎么做

**须串行：先 REST+MCP（只读 Context 列表并挂上），再 jobs/调度器。** 两步都会改 `lifespan` / `create_app`，禁止并行。

1. （须串行）从 Context 挂 FastAPI 子路由和 MCP 工具；禁用插件不暴露。完成前不要动 `JobSettings`。
2. （须串行，等第 1 步）插件 `JobDescriptor` + handler 登记；调度器按 `JOBS` 读插件 cron 键，不再 `getattr(runtime.jobs, ...)` 一条路走到黑。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `jobs/tasks/*.py` 里已有一等任务。

做完跑：插件 REST 404-when-disabled；MCP 工具列表不含禁用插件；插件 job 能 enqueue / 调度器 rebuild 后能看到插件 cron；一等 jobs 回归（`tests/unit/test_job_registry.py`、scheduler 相关测）。子代理不要 commit。

---

## 挂 REST 与 MCP

- **目标：** 插件在 `register` 里交出的 router / MCP 工具在进程启动后可用；命名空间不跟一等撞车；`enabled=false` 时对外消失。
- **位置：** REST 挂在 `/api/v1/plugins/{id}/...`（插件 router 不要自带此前缀以外的顶层路径）。MCP 工具名遵守 [0009](../../../adr/0009-mcp-tool-conventions.md)，前缀 `plugin_<id>_` 或 `plugin.<id>.`（与现有 `snake_case` 工具名选一种并在 ADR 0013 里写死）。`mount_mcp` / `build_mcp_server` 在加载插件之后登记。`create_app` 对每个已加载且 enabled 的插件 `include_router`。禁用：中间件或依赖里读 02 的 `enabled`，下一请求 404；MCP 每请求（或每次 list tools）过滤，以便热关。
- **思路：** 复用 FastAPI `APIRouter` 和现有 `server.tool`。不要让插件 `include_router` 到 `/api/v1` 根上。不要改 `mcp.enabled` 的 404 语义。OpenAPI 会随已加载插件变化；CI 的 `make gen-types` 只保证一等 + 内置示例（07）出现。第三方插件的路径不要求写进 `schema.d.ts`。

---

## 插件 jobs 与调度器不再写死字段

- **目标：** 插件可以 `register(JobDescriptor)` + `register_handler`；可 cron / interval / 仅手动；`GET /api/v1/admin/jobs` 能列到；禁用插件的 job 不跑。
- **位置：** `core/job_registry.py` 的 `register` / `cron_job_descriptors`（cron 键不要强制 `settings_prefix="jobs"`：插件用 `plugin_<id>` 这类前缀，写入 02 的插件设置通道而不是 `runtime.jobs`）。`jobs/scheduler.py` `create_scheduler` / `rebuild_from_bound_deps` / `reschedule_from_runtime`、`domain/jobs/schedule.py` `job_enabled` / `next_run_at`：按 descriptor 取开关和时刻，**禁止**继续假定所有键都在 `JobSettings` dataclass 上。
- **思路：** 一等 cron 仍可走现有 `jobs.*` 描述符与 `RuntimeSettings.jobs`，不要把一等键迁出注册表。插件 cron 的 enabled/hour/minute 用插件 admin 描述符（02）。`rebuild_scheduler` 已有 `on_change`：插件改自己的调度键时，要么复用 `OnChange.REBUILD_SCHEDULER`（会进主枚举，需评估），要么插件设置 PATCH 成功后显式调 `rebuild_scheduler`。不要为插件再做一套队列。`system.restart` 仍是一等 job。
