状态：已完成（集成测见 needs-human/02-integration-tests-no-postgres.md）

# 02 · 错误日志后端

范围：**大**（迁移 + structlog 挂钩 + 领域/API/清理）。本批 2 条。

主要文件：`src/meridian/core/logging.py`、`src/meridian/core/log_settings.py`（或 settings 注册处）、`src/meridian/db/models/`、migration、`domain/` 新 error_log 服务、`api/v1/admin_*.py`（新建路由）、`domain/.../cleanup`、相关 integration 测试。

不要顺手改：`JobsPanel` / 任务详情 GET（[03](03-job-detail-api.md)、[04](04-jobs-ui.md)）；不要改 DAV/audit 语义。

## 怎么做

**须串行：先存库与入库挂钩，再 API/清理。** 同一批内可再拆子代理，但不要与 [03](03-job-detail-api.md) 并行改同一 `admin.py` / `schemas/admin.py`——本批用**独立** `admin_logs` router + 独立 schema 模块更稳。

1. （须串行）表 + model + migration + structlog 入库（含 `source`/`plugin_id` 绑定约定）+ `logging.error_log_level` 热更新路径。
2. （须串行，等 1）`list_page` 服务 + `GET` 管理 API + `retention.error_log_days` 挂进 cleanup + 集成测。
3. 子代理不指定 `model`（除非用户点名）。抢写时优先独立文件，少碰 `admin.py` 任务段。

做完跑：新/改 integration（写入阈值、列表筛选、清理）；现有 `test_app_settings` 里 logging 热更新若受影响则补。子代理不要 commit。

---

## 入库与软区分

- **目标：** 达到 `logging.error_log_level`（默认 `ERROR`）的事件写入错误日志表；stdout 行为不变；能区分 system vs plugin（字段或从 logger/event/`plugin_id` 推断）；job 上下文若有则尽量带上 `job_name`/`run_id`（contextvars 或显式 kwargs，与 [01](01-adr-and-contracts.md) 一致）。
- **位置：** `core/logging.py`、`configure_logging` / `OnChange.RECONFIGURE_LOGGING`；插件侧复用 `get_logger`，可选在 worker/`PluginContext` 绑定（**不要**空壳 `PluginContext.log` 若只是同义封装且不绑字段）。
- **思路：** Processor/Handler 异步或短事务写入时注意：失败不得拖垮请求/job（吞掉入库错误并打一条 stdout）。级别比较用标准 logging 等级。示例插件不必为了演示刷 ERROR。**不要**把 `job_runs.error` 再复制进此表作为唯一来源（可并存：exception 事件自然入库）。

---

## 列表 API 与保留清理

- **目标：** 管理员可 cursor 分页拉取错误日志，并按 level/source/plugin_id/时间（及契约里的其它筛选项）过滤；超期行由现有 cleanup 删掉。
- **位置：** 新 domain service；`GET /api/v1/admin/...`（路径以 01 契约为准）；`CleanupService.purge` + settings 注册；OpenAPI → 之后 `make gen-types`（可本批或 UI 批再生成，但 schema 本批先稳）。
- **思路：** 复用 `clamp_limit`、`(created_at, id)` 类 cursor（对齐 audit/DAV）。权限：仅 admin。**不要**在无筛选时一次拉全表；**不要**新造第二套清理 job。
