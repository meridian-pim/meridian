# 后台错误日志 + 任务筛选/详情

让管理员能：**按等级入库并筛选错误日志**（默认只收 ERROR；插件/系统软区分），并在**后台任务**页用上已有分页/筛选，用 Dialog + GET 看完整报错与更多字段。审计 / DAV 调试 / 同步错误等**现有可查管道不动口径**，不并进「进程全量日志」产品。

对照：[`docs/00-product.md`](../../../00-product.md) Phase 9 Logs、[`docs/10-jobs.md`](../../../10-jobs.md)、[`docs/09-settings.md`](../../../09-settings.md)、[`docs/11-ui-design.md`](../../../11-ui-design.md)、[`docs/adr/0006-jobs-platform.md`](../../../adr/0006-jobs-platform.md)、现有 `/admin/jobs` / `/admin/history` / `/admin/debug`。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理模型：无额外要求时不指定 `model`（走自动/继承）；用户点名再用指定模型
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-adr-and-contracts.md) | 小 | 2 | 先钉存储/设置/路由/不做清单，避免后端各写各的 |
| [02](02-error-log-backend.md) | 大 | 2 | 错误日志入库 + 列表 API + 清理；后续 UI 依赖 |
| [03](03-job-detail-api.md) | 中 | 2 | 任务详情 GET；与 02 抢 `admin` 大文件则串在 02 后 |
| [04](04-jobs-ui.md) | 中 | 2 | 任务页接筛选/分页 + Dialog 详情（依赖 03） |
| [05](05-error-log-ui.md) | 中 | 2 | 后台错误日志页（依赖 02） |

**执行顺序：** `01` → `02` → `03` → 然后 **`04` 与 `05` 可同一轮并行**（文件不重叠：JobsPanel vs 新 Logs 页；共享 `admin.ts` / `queryKeys` / locales / router / nav 时由主会话收口或约定 04 先改共享壳再开 05）。

## 需求 / 决策 → 批号

| 原句 / 决策 | 落在 |
|---|---|
| 错误日志入库；等级可调，默认 ERROR；别的继续用现有可查管道 | 01、02、05 |
| 插件 vs 系统：同一管道，事件带 `source` / `plugin_id`，后台可筛（软区分） | 01、02、05 |
| 任务页分页与筛选（接上已有 API：`job` / `state` / `status` / cursor） | 04 |
| 详情展示用 Dialog；另加 GET 取更多信息；完整报错可看可复制 | 03、04 |
| 不做：进程全量 DEBUG/INFO 入库、第二套 logger、用 audit/DAV 表当错误控制台、改 VTODO「待办」页 | 01「不做」 |

默认落地（未再问，执行时按此除非改计划）：

- 新设置：`logging.error_log_level`（默认 `ERROR`）+ `retention.error_log_days`（建议默认 `90`，走现有 cleanup）
- 导航：新增 `/admin/logs`（产品 Phase 9「Logs」），与 History / Debug 并列
- 错误日志**不**替代 `job_runs.error`；任务完整堆栈仍以 job 详情为主，进程 ERROR 事件另表可查
