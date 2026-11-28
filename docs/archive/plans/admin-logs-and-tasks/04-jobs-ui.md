状态：已完成

# 04 · 后台任务页：筛选、分页、详情 Dialog

范围：**中**（前端为主，接已有 list API + 03 的 GET）。本批 2 条。

主要文件：`frontend/src/components/admin/JobsPanel.vue`、`frontend/src/api/admin.ts`、`queryKeys.ts`、`locales/*/admin.ts`；可选小组件放 `components/admin/`（错误正文 Dialog）。

不要顺手改：错误日志页（[05](05-error-log-ui.md)）；不要改 `api/v1/tasks.py`（用户待办）。

## 怎么做

**依赖 [03](03-job-detail-api.md)。** 与 [05](05-error-log-ui.md) **可同一轮并行**，但若都要改 `admin.ts` / `queryKeys` / `router` / `nav` / locales：约定 **本批先改共享壳里 jobs 所需部分**，或主会话串行合并共享文件；两批不要同时手改同一 locale 大段。

1. （可与 05 并行；文件：JobsPanel + jobs API 客户端）筛选 + 双列表分页对齐其它 admin 无限查询模式（在复合 `AdminJobsOut` 约束下尽量靠近 `useInfiniteQuery`/现有 load-more，消除「只带 cursor、不带 filter」的 bug）。
2. （须串行于本批筛选之后或同 PR）详情 Dialog：点行 → GET 详情 → 展示完整报错（等宽、可复制）+ progress/checkpoint/stats/payload。
3. 子代理不指定 `model`（除非用户点名）。

做完跑：若有/可补 `JobsPanel` 单测；至少手工验收路径写在 PR 说明。子代理不要 commit。

---

## 接上筛选与分页

- **目标：** 管理员能按 job 名、队列 state、run status、`include_hidden` 筛选；队列与 runs 都能「加载更多」，且翻页时**带着当前筛选**。
- **位置：** `JobsPanel.vue`、`fetchAdminJobs` / `AdminJobsQuery`、`queryKeys.admin.jobs`。
- **思路：** 后端能力已在；把 UI 从「只用 include_hidden」补全。筛选控件风格对齐 History/SyncRuns（本地 Select）即可，不必上 URL（DAV debug 那种）除非顺手。**不要**客户端二次 filter 全量结果；**不要**新建第二张任务表。

---

## 详情 Dialog + 完整报错

- **目标：** 点队列行或 run 行打开 Dialog；经 GET 拉取详情后展示完整错误文本及其它已有结构化字段；可复制。
- **位置：** `JobsPanel.vue` + 小 Dialog 组件；调用 [03](03-job-detail-api.md) 的客户端方法；文案 `admin.jobs.*`。
- **思路：** 展示形式对齐用户选定的「A」；数据来源用「B」的 GET（不要只信表格单元格里可能未刷新的旧行）。长文本参考 `DavRequestBody` 的 Dialog 密度，**不要**上 app 侧 `ResponsiveDetailPanel`。敏感信息：不做新一轮截断则在文案/文档注明 traceback 可能含路径。
