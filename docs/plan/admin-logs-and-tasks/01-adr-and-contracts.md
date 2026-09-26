状态：已完成

# 01 · ADR 与契约

范围：**小**（只改文档/约定，不定实现补丁）。本批 2 条。

主要文件：`docs/adr/`（新建）、`docs/03-data-model.md`、`docs/04-url-namespace.md`、`docs/09-settings.md`、`docs/11-ui-design.md`（相关小节）、`docs/10-jobs.md`（详情 GET 一句）。

不要顺手改：实现代码（[02](02-error-log-backend.md) / [03](03-job-detail-api.md)）；不要重写阶段总计划 `phase-09` 全文。

## 怎么做

**同文档族，主会话或 1 路子代理一次做完（不必拆）。**

1. （不必拆）按下面两条改契约文档；子代理不指定 `model`（除非用户点名）。
2. 做完：人工过一遍「不做」是否写死；无需跑单测。

---

## 错误日志：存储、等级、软区分

- **目标：** 约定「仅达到阈值等级的进程日志事件」写入专用表；默认阈值 `ERROR`；事件带 `source`（`system` | `plugin`）与可选 `plugin_id`；stdout structlog **仍保留**；审计 / DAV 调试 / 同步错误 / `job_runs.error` 口径不变。
- **位置：** 新 ADR（建议 `docs/adr/0016-error-log-store.md` 或下一可用号）；`docs/03-data-model.md` 新表；`docs/09-settings.md` 增加 `logging.error_log_level`、`retention.error_log_days`；`docs/06-conventions.md` 若需补一句「禁止第二套 logger」。
- **思路：** 表字段至少：时间、level、logger/event、message、结构化字段（JSONB）、`source`、`plugin_id`、可选 `request_id` / `job_name` / `run_id`（有则带）。入库经现有 `get_logger` / structlog processor 或 handler，**不要** loguru/文件轮转并行栈。阈值热更新应对齐 `reconfigure_logging`（或明确写「改后需 apply」）。列出明确**不做**：INFO/DEBUG 默认入库、插件独立物理库、把 audit/DAV 当错误控制台。

---

## 后台路由与任务详情契约

- **目标：** URL/OpenAPI 级别写清：错误日志列表（cursor + 筛选项）、任务 run/queue 详情 GET；UI 放 `/admin/logs` 与现有 `/admin/jobs` Dialog。
- **位置：** `docs/04-url-namespace.md`；`docs/11-ui-design.md`（admin 侧栏 + Logs / Jobs 详情交互各一小段）；`docs/10-jobs.md` 补 HTTP 详情（与 CLI `jobs show` 对齐语义）。
- **思路：** 列表筛选建议：`level`、`source`、`plugin_id`、`since`/`until`、可选 `q`（event/message）；分页用现有 `limit`+`cursor`。任务详情：`GET .../jobs/runs/{run_id}` 和/或 `GET .../jobs/queue/{queue_id}`（选一主一辅或两者都写清），返回已有列 + 完整 `error`/`last_error`/`progress`/`checkpoint`/`stats`/`payload`。注明 Jobs UI 筛选项对齐已有 query：`job`/`state`/`status`/`include_hidden`。新路由优先独立 router 文件，避免继续胀 `admin.py`（实现批落实）。
