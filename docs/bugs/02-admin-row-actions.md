# 02 · 管理后台空「更多」菜单

状态：已完成

范围：**小**（共享表格一行条件渲染）。本批 1 条。GitLab **#26**。

主要文件：`frontend/src/components/common/DataTable.vue`、`CredentialsPanel.vue`、`JobsPanel.vue`、`DataTable.spec.ts`（若无则补）。

不要顺手改：[01](01-task-due-vs-start.md) 待办日期；[03](03-context-menu-hover.md) 用户侧右键；History/DAV 日志列内按钮迁进菜单；给 SyncRuns 硬加 ⋯。

## 怎么修

**同文件根因，不必拆。** 主会话一次做完。

1. **（主会话）** `DataTable`：`getRowActions(row)` 为空时不渲染该行 Dropdown；有 `getRowActions` 但本行无动作则不显示 ⋯。
2. **（不必拆）** `CredentialsPanel.rowActions`（已吊销 `[]`）、`JobsPanel.queueActions`（成功等终态 `[]`）保持返回空，依赖表格隐藏。不要塞假菜单项。
3. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改用户侧 `ItemContextMenu`。

修完跑：`pnpm test -- DataTable`（补「空 actions 无 ⋯」）。子代理不要 commit。

---

## 管理后台有些项目更多菜单是空的

- **现象：** 只要传了 `get-row-actions`，每行都画 ⋯。`DropdownMenuContent` 对 `getRowActions(row)` 做 `v-for`；返回 `[]` 时点开是空下拉。已确认：凭证已吊销行；作业队列非 pending/running/failed/cancelled 的终态行。Users / Collections / ExternalSync 源列表有真实项。SyncRuns / 运行历史 / Audit 等**没有**行 ⋯，不是本 bug。
- **位置：** `DataTable.vue` 行操作列；`CredentialsPanel.vue` `rowActions`；`JobsPanel.vue` `queueActions`。契约 `docs/11-ui-design.md` §14.1 要次要操作进 ⋯，未要求无操作仍显示。
- **思路：** 空数组不渲染触发器。复用现有 `DataTableRowAction`，不要第二套行菜单。不要给只读表硬加 ⋯。
