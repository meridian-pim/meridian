# 03 · 日历条视觉：标题加粗 + 已完成代办删除线

状态：已完成

范围：**小**（同一组件两处 class）。本批 2 条。

主要文件：`frontend/src/components/calendar/CalendarEventBar.vue`、`frontend/src/components/calendar/__tests__/calendarEventBar.spec.ts`。

不要顺手改：`CalendarToolbar.vue`（那是区间标题不是事件标题）；`CalendarEngine.vue`；`TimeRecordBlock.vue`；`fullcalendar-theme.css`（除非加粗需要全局规则）；`TaskRow.vue`（已有 `line-through`，不动）。

## 怎么修

同文件两处 class，**不必拆子代理**。主会话一次改完。

1. 标题 `span.truncate` 加 `font-medium`（或 `font-semibold`，对齐 Tooltip 里已有的 `font-medium`）。
2. 标题 style binding 加 `'line-through': completed || cancelled`（现在只有 `cancelled`）。

修完跑：`pnpm test -- calendarEventBar`。子代理不要 commit。

---

## 日历视图下，项目标题加粗

- **现象：** 网格条标题在 `CalendarEventBar.vue` L117 是 `<span class="truncate">{{ titleText }}</span>`，无 `font-weight`。Tooltip 里已有 `font-medium`（L179），网格内缺失。
- **位置：** `CalendarEventBar.vue` L117 标题 span。
- **思路：** 加 `font-medium`。只改展示层，`CalendarEngine` 的 `title`/`extendedProps` 不动。

## 日历视图显示的代办如果已完成不是直接隐藏，正常显示但标题增加删除线

- **现象：** `taskToCalendarEvent` 设 `completed: isOccurrenceCompleted(task)`。`CalendarEngine.eventClass` 给 completed 加 `meridian-event-completed`（opacity 0.9）。但标题只有 `cancelled` 有 `line-through`（L94），**completed 无删除线**。完成后的代办实际仍从 API 返回（`view: 'all'` 不 exclude COMPLETED），但没有视觉区分。
- **位置：** `CalendarEventBar.vue` L23–24（`completed` prop 已读）、L94（`'line-through': cancelled`，缺 `completed`）。`fullcalendar-theme.css` L164–167（`.meridian-event-completed` 仅 opacity）。列表 `TaskRow.vue` L173 已有 completed `line-through`——对齐。
- **思路：** 在 `CalendarEventBar` 标题的 `'line-through'` 条件加 `|| completed`。可选保留 `meridian-event-completed` opacity。测试补 completed + strikethrough 断言。
