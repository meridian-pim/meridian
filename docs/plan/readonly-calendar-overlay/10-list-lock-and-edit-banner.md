# 10 · 列表开锁标记 + 只读编辑提示

状态：已完成

范围：**小**（纯前端样式与文案，文件几乎不重叠）。本批 2 条。

主要文件：`frontend/src/components/calendar/CalendarEventBar.vue`、`frontend/src/components/tasks/TaskRow.vue`、`frontend/src/components/calendar/EventEditor.vue`、`frontend/src/components/tasks/TaskEditForm.vue`（必要时 `TaskEditPanel.vue`）、`frontend/src/locales/{zh-CN,en-US}/calendar.ts`、`frontend/src/locales/{zh-CN,en-US}/tasks.ts`、对应 `*.spec.ts`。

不要顺手改：[11](11-detail-overlay-panel.md) 的详情徽章/清除覆盖按钮、[12](12-overlay-delete-caldav.md) 的 DAV/写服务、Widget 行、搜索结果、覆盖层历史。

## 怎么做

**两条文件不重叠 → 2 路并行，必须等齐。**

1. （可并行）事件条 + 待办行：有覆盖时闭锁→开锁；locale / a11y；单测。
2. （可并行）事件编辑器 + 待办编辑表单：只读/覆盖编辑时顶部或保存区旁提示文案。
3. 子代理不指定 `model`。不要两路同时改同一 locale 文件的同一键——日历锁/横幅进 `calendar.ts`，待办进 `tasks.ts`。

做完跑：`calendarEventBar.spec.ts`、`taskRow.spec.ts`；有编辑器测则一并跑。子代理不要 commit。

---

## 列表：有覆盖的只读项用开锁

- **目标：** 事件列表/格子条与待办列表里，源只读且已有覆盖（`patch` / `add` / `hide` 或 `overlay_hidden`）时，锁图标换成打开的锁；纯只读无覆盖仍用闭锁。现有 `meridian-event-overlay*` 下划线/浅色保留。
- **位置：** `CalendarEventBar.vue`（现一律 `Lock` + `data-testid="event-readonly-lock"`）、`TaskRow.vue`（`sourceReadonly` 时 `Lock`）、`calendarEventBar.spec.ts`、`taskRow.spec.ts`、locale aria 文案。
- **思路：** 复用 Lucide `LockOpen`。判定与现有 `overlayMarked` / `item.overlay` 对齐。不要动 Widget / 搜索。不要为开锁新建样式体系。

---

## 编辑页：更改将保存到覆盖层

- **目标：** 只读集合（或 overlay-add）上打开编辑时，保存按钮旁或页顶显示「正在编辑只读项目，更改将保存到覆盖层。」（英文本地化同步）。
- **位置：** `EventEditor.vue`、`TaskEditForm.vue` / `TaskEditPanel.vue`；`canOverlayEdit` / `isReadonlyCollection` 已有。locale 新键。
- **思路：** 纯提示，不改保存管线（写服务已走 overlay）。创建路径继续用现有 `overlayCreateHint`，本条只覆盖编辑。不要禁用保存、不要改成「不能编辑」。
