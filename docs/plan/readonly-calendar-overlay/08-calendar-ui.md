# 08 · 日历 UI：自然编辑与样式

状态：已完成

范围：**大**（`CalendarView.vue` 是枢纽，禁写闸门、拖拽、详情、复制全在这）。本批 2 条。

主要文件：`frontend/src/views/app/CalendarView.vue`、`frontend/src/components/calendar/CalendarEngine.vue`、`CalendarEventBar.vue`、`occurrence.ts`、`taskCalendar.ts`、`types.ts`、`EventDetails.vue`、`EventEditor.vue`、`EventEditorFields.vue`、`eventCreate.ts`、`frontend/src/components/form/CollectionPicker.vue`、`frontend/src/styles/fullcalendar-theme.css`、`frontend/src/api/events.ts`、`frontend/src/locales/*/calendar.ts`。

不要顺手改：[09](09-tasks-ui.md) 的 `TasksView.vue` / `TaskRow.vue`（日历里的待办勾选可在本批用同一 complete API，列表页留给 09）、`isReadonlyCollection` 的集合级语义、`copyEvent` 切断联系、`EventQuickAdd.vue`（未接线，不要复活）、工时条、`TasksView` 里名叫 `overlayConstrains` 的侧栏过滤。

## 怎么做

**同目录多文件、且都汇总到 CalendarView：不要两路并行改 `CalendarView.vue`。** 样式链路可先做，再接线闸门；或主会话一次做完。

1. （须串行）occurrence DTO → `CalendarEvent` 增加 overlay / hidden；`CalendarEventBar` + theme class（覆盖标记、隐藏浅色）。完成前不要打开编辑入口，避免无样式的可写只读条。
2. （须串行，等第 1 步）把 `openEdit` / `onDelete` / `applyTimeChange` / `onSelect` 对只读 occurrence 改为走覆盖层 API；创建可选只读日历；保留复制。重复范围继续 `promptRecurrenceScopeIfNeeded`。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要并行改 `ItemContextMenu.vue` 的默认 can-edit 语义（联系人/待办共用）；日历只用现有 `#extra` 或把只读项的 edit 当 overlay，文案用 locale。

做完跑：`calendarEventBar.spec.ts`、`calendarView.spec.ts`、只读相关测：只读事件能保存且 `copy` 仍在；隐藏条仍渲染且 opacity 低于普通 overlay；拖时间会问范围并 PATCH overlay。子代理不要 commit。

---

## 覆盖 / 隐藏样式

- **目标：** 有覆盖的事件一眼能看出来；被覆盖层隐藏的事件仍在格子里但浅色；源只读的斜纹+锁 **保留**。
- **位置：** `types.ts`、`occurrenceToCalendarEvent` / `taskToCalendarEvent`、`CalendarEventBar.vue`、`fullcalendar-theme.css`。API 字段来自 04 的 OpenAPI，`make gen-types` 后扩 `api/events.ts`（禁止手写 REST 类型）。
- **思路：**
  - 新 class，例如 `meridian-event-overlay` / `meridian-event-overlay-hidden`。隐藏用降透明度，**不要**复用 `cancelled` 删除线（那是 ICS STATUS）。
  - 只读待办条今天没有斜纹、只有锁；覆盖标记两者都要能叠。
  - Widget 事件行本批可不动（07 只保证数据；若时间够、且不 import 日历组件，可在 `EventRow.vue` 本地加淡显，否则留给 09 或本条顺手但不跨包 import）。

---

## 只读事件当可覆盖来编辑

- **目标：** 用户点只读事件就能改/删/拖/在这本日历上新建；保存走 overlay；「复制到我的日历」仍在详情里。
- **位置：** `CalendarView.vue` 的 `isOccReadonly` 闸门、`EventDetails.vue` 按钮、`EventEditor.persist`、`CollectionPicker` 创建源、`openCopy`。
- **思路：**
  - 不要改 `isReadonlyCollection()` 让集合变成 local。新建默认仍优先可写日历，但选择器要能选只读日历（仅作为 overlay-add 目标），编辑中锁死 `calendarId`（换日历仍是 copy）。
  - 删除 = overlay hide，不是回收站；详情提供「清除覆盖」回到原文（含取消隐藏）。
  - `startEditable`：只读 occurrence 对覆盖后用户放开，drop/resize 走 overlay PATCH + 范围三选一。
  - 无只读、无 local 时仍 Toast 不能建；有只读即可 overlay-add。
  - 改 `docs/11` 若 01 已写，本批只实现。locale 中英一起改。
