# 11 · 详情「覆盖层」面板与清除入口收敛

状态：已完成

范围：**中**（事件/待办详情交互；可复用现有 clear API，一般不必新后端）。本批 2 条。

主要文件：`frontend/src/components/calendar/EventDetails.vue`、`frontend/src/views/app/CalendarView.vue`、`frontend/src/components/tasks/TaskDetailSummary.vue`（或等价摘要区）、`TaskEditPanel.vue`、`TaskEditForm.vue`、`frontend/src/api/events.ts`、`frontend/src/api/tasks.ts`、locale、相关 `*.spec.ts`。

不要顺手改：[10](10-list-lock-and-edit-banner.md) 的列表锁/编辑横幅（可同轮但勿抢同一文件）、[12](12-overlay-delete-caldav.md)、覆盖层历史 UI、改 ADR 0014、新建第二套删除语义。

## 怎么做

**事件与待办可 2 路并行**（不同 Vue 树）；若共享一个新小组件则先主会话抽出组件再并行接线。

1. （不必拆 / 或先主会话）若需要共用 Sheet/对比块：先落一个小组件，再接线。
2. （可并行）事件详情：可点「覆盖层」→ 看类型 + 当前字段 vs 原文（`EventOut.raw_data` 解析原文；字段区已是覆盖后）；面板内删除/清除覆盖；去掉详情底部「清除覆盖」。
3. （可并行）待办详情：同样徽章/面板/清覆盖；去掉 `TaskEditPanel` / `TaskEditForm` 底部清除按钮。
4. 子代理不指定 `model`。清覆盖继续 `clearEventOverlay` / `clearTaskOverlay`（`POST …/overlay/clear`）。**不做**覆盖层历史。不要为对比再开 MCP 式 REST，除非 `raw_data` 不够用再补最小 `GET`（默认不做）。

做完跑：`calendarView.spec.ts`（含 overlay clear）、事件/待办详情相关单测。子代理不要 commit。

---

## 事件详情：可点覆盖层 + 内嵌清除

- **目标：** 有覆盖时显示可点「覆盖层」（文案按 issue；可与现有「覆盖 / 仅覆盖层 / 已隐藏」区分类型）。点开后能看覆盖状态与原文信息；可在此清除覆盖；详情操作区不再单独放「清除覆盖」。
- **位置：** `EventDetails.vue`（现静态 `overlay-badge` + 底部 `clear-overlay`）、`CalendarView.onClearOverlay` 仍可被面板调用。
- **思路：** 原文用已有 `fetchEvent` → `raw_data`（镜像原文 ICS）；展示层用现有解析或轻量字段对比即可。`overlay === 'add'` 无远端原文，说明「仅覆盖层」。删除覆盖 = clear，不是 `DELETE` 资源（那是 hide）。资源 `HistoryDrawer` 保留，不等于覆盖层历史。

---

## 待办详情：对齐同一套覆盖层入口

- **目标：** 待办详情同样有可点覆盖层入口、可清覆盖；去掉分散的「清除覆盖」按钮。
- **位置：** `TaskEditPanel.vue`、`TaskEditForm.vue`、`TaskDetailSummary.vue`（若无摘要则挂在面板头）；`clearTaskOverlay`。
- **思路：** 与事件同一交互语言，勿各写一套文案语义。隐藏态仍浅色列表，不在详情里用 CANCELLED 冒充。
