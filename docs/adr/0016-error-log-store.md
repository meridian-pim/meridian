# 0016 · 进程错误日志入库，与任务/审计分渠

- 状态：已采纳
- 日期：2026-09-26

## 背景

管理侧需要能查「刚才崩了什么」，但不该把 stdout 全量 DEBUG/INFO 灌进库。
审计（`audit_log`）、DAV 调试（`dav_request_log`）、同步错误、`job_runs.error`
已经是各自口径；产品 Phase 9 的「Logs」长期空缺。插件与宿主共用
`structlog`（见 [0013](0013-plugin-runtime.md)），没有第二套物理日志库。

## 决策

1. **专用表 `error_log`（名称以实现为准）** 只收达到阈值等级的进程日志事件。
   默认阈值 `ERROR`（注册表 `logging.error_log_level`）。stdout structlog
   **仍保留**（`logging.level` / `logging.format` 不变）。
2. **软区分插件 vs 系统**：同一管道；事件带 `source`（`system` | `plugin`）
   与可选 `plugin_id`。不建插件独立日志表。
3. **可选关联字段**（有则写）：`request_id`、`job_name`、`run_id`。
   任务完整堆栈仍以 `job_runs.error` / `job_queue.last_error` 为主；
   本表不替代任务错误，exception 事件入库可与之并存。
4. **入库**经现有 `get_logger` / `configure_logging` 的 processor 或 handler；
   阈值变更走 `reconfigure_logging`（与 [0007](0007-hot-reload-and-restart.md) 一致）。
   入库失败不得拖垮请求或 job。
5. **保留** `retention.error_log_days`（默认 90），挂现有 cleanup，不新造清理 job。
6. **管理面**：`GET /api/v1/admin/error-logs`（cursor + 筛选）与 SPA `/admin/logs`。
   路由实现优先独立 router，少继续胀 `admin.py`。

## 否决的方案

**A. 进程全量日志入库**  
默认收 DEBUG/INFO。库暴涨、噪音大、和 stdout 运维重复。否决。

**B. 插件独立物理库 / 第二套 logger（loguru、文件轮转）**  
与「禁止 print、一律 structlog」及插件同进程模型冲突。否决。

**C. 用 `audit_log` / `dav_request_log` 当错误控制台**  
审计是谁做了什么；DAV 调试含正文且靠开关。口径不同。否决。

**D. 只靠 `job_runs.error`、不做进程错误表**  
非 job 路径的 ERROR（启动、HTTP、插件 search 失败等）仍无管理面。否决为本轮边界。

## 后果

**好的：** 管理页能按 level / source / plugin / 时间筛错误；任务详情与错误日志分责清晰。

**代价：** 多一张表与一条 cleanup 窗口；structlog 路径多一次写库（须失败隔离）；
traceback 入库可能含路径，与现有 job error 同样不在本轮做同步式脱敏。
