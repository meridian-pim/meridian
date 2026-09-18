# 07 · 日历视图显示工时记录

状态：已完成

范围：**大**（新 kind + 查询 + 开关 + 浅色样式 + 点击行为）。本批 1 条。

主要文件：`frontend/src/views/app/CalendarView.vue`、`frontend/src/components/calendar/CalendarToolbar.vue`、`frontend/src/stores/ui.ts`、`frontend/src/components/calendar/types.ts`、`frontend/src/components/calendar/CalendarEngine.vue`、`frontend/src/components/calendar/CalendarEventBar.vue`、`frontend/src/styles/fullcalendar-theme.css`、新建 `frontend/src/components/calendar/timeCalendar.ts`、`frontend/src/locales/zh-CN/calendar.ts`、`frontend/src/locales/en-US/calendar.ts`。

不要顺手改：`TimeView.vue`/`TimeTimeline.vue`/`TimeRecordEditor.vue`/`TimeRecordBlock.vue`（工时模块独立）；`taskCalendar.ts`（除非共用映射基础设施）。

## 怎么修

**须等 [03](03-event-bar-visual.md)**（CalendarEventBar 视觉定稿）。独立大功能，**可拆 2 路子代理**：

1. **（子代理 A）数据层**：
   - `ui.ts`：`calendarShowTimeRecords` + localStorage（默认 false），镜像 `calendarShowTasks` 模式。
   - 新建 `timeCalendar.ts`：`timeRecordToCalendarEvent` + 窗口内 `fetchTimeRecords`；`kind: 'time'`。
   - `types.ts`：`CalendarEvent.kind` 扩为 `'event' | 'task' | 'time'`。
   - `CalendarView.vue`：`recordsQuery`、`calendarEvents` 合并；关开关时若开着工时详情则 `confirmLeave`（照 `onShowTasksChange`）。
   - `CalendarEngine.vue`：`kind === 'time'` 禁拖拽/编辑。
   - 文件：`ui.ts`、`timeCalendar.ts`（新）、`types.ts`、`CalendarView.vue`、`CalendarEngine.vue`。

2. **（子代理 B，可与 A 并行 — 不抢文件）视觉层**：
   - `CalendarToolbar.vue`：第二个 Switch + i18n。
   - `CalendarEventBar.vue`：`kind === 'time'` 时的标识/样式（可选小图标）。
   - `fullcalendar-theme.css`：`.meridian-event-time-record` 降 opacity 或淡色处理。
   - 文件：`CalendarToolbar.vue`、`CalendarEventBar.vue`、`fullcalendar-theme.css`、locale。

3. 子代理 `model`：**`claude-4.6-opus-high-thinking`**。创建后必须等齐。

修完跑：`pnpm test -- calendarEventBar calendarView`。子代理不要 commit。

---

## 像日历视图可以展示代办一样，增加一个开关，打开后日历视图可以显示工时记录信息

- **现象：** 「显示待办」已实现：`CalendarToolbar` Switch → `ui.calendarShowTasks` → `tasksQuery` → `taskToCalendarEvent` → 并入 `calendarEvents`。工时没有日历叠加；`TimeView` 单独用 `fetchTimeRecords`。`TimeRecordOut` 有 `started_at`/`ended_at`/`description`/`linked_summary`/`linked_resource_id`。`CalendarEvent.kind` 只有 `'event' | 'task'`。
- **位置：** `ui.ts`（`calendarShowTasks`/`setCalendarShowTasks`/`CALENDAR_TASKS_STORAGE_KEY` — 可镜像）；`CalendarToolbar.vue` L102–112（`showTasks` Switch）；`CalendarView.vue` L236–299/L583–588/L1085–1091（tasks 查询与 `onShowTasksChange`）；`taskCalendar.ts`（映射模板）；`types.ts` L34（`kind`）；`api/time.ts`（`fetchTimeRecords`）。
- **思路：** `ui.ts` 加 `calendarShowTimeRecords`（默认 false）。新建 `timeCalendar.ts`（`timeRecordToCalendarEvent` + fetch）。`types.ts` kind 扩 `'time'`。`CalendarView` 加 `recordsQuery` + 合并。`CalendarToolbar` 第二个 Switch。浅色：加 `.meridian-event-time-record` class 降 opacity 或淡色。点击开 `TimeRecordEditor` 或跳转，不当普通 event 编辑。复用 `CalendarEventBar`，不新建 FC 插件。
