# 06 · 日历/工时工具栏：日期跳转 + 周数显示

状态：已完成

范围：**中**（工具栏交互增强 + 标题格式化）。本批 2 条。

主要文件：`frontend/src/components/calendar/CalendarToolbar.vue`、`frontend/src/views/app/CalendarView.vue`、`frontend/src/views/app/TimeView.vue`、`frontend/src/locales/zh-CN/calendar.ts`、`frontend/src/locales/en-US/calendar.ts`。

不要顺手改：`CalendarEngine.vue`（除非补 `gotoDate` 暴露）；`lib/naturalDate.ts`（除非复用 `startOfWeek`）；`ContentToolbar.vue`；日历筛选/filter（[05](05-quick-filters.md)）；工时轴渲染（[08](08-time-week-view.md)）。

## 怎么修

两条同改 `CalendarToolbar`，**不必拆子代理**。可并行改 `TimeView`（不同文件），但工具栏共用标题格式，**建议主会话一次做完**。

1. 标题改可点（button/link）；popover 内嵌 `NaturalDateInput` 或裸 `Input type="date"`；选中后 emit `update:date`，父级写 URL + `controller.gotoDate`（遵守 §9.7 锚点语义）。
2. `view === 'week'` 时用 `date` + `weekStart` 算「YYYY年M月第N周」显示（可在 `CalendarToolbar` 或 `calendar/date.ts` 新 helper）；其它视图仍用 `controller.view.title`。
3. `TimeView` 同样 popover + date input；`setDate(ymd)` 已有。
4. i18n：`zh-CN`/`en-US` `calendar.ts` 周标题模板。

修完跑：手动验证周/日/月视图标题 + 日期跳转。子代理不要 commit。

---

## 工时、日程两个日历视图支持跳转，点击左上角日期后显示输入框和日期选择器

- **现象：** 日程 `CalendarToolbar` L82–86：`h2` 展示 FC `controller.view.title`（如「2026年8月18日–24日」），**不可点**，无 picker。工时 `TimeView` L207：`h1` 展示 `date`（`YYYY-MM-DD`），**不可点**。
- **位置：** `CalendarToolbar.vue` L33/L82–86（`title` computed，静态 `h2`）；`TimeView.vue` L42–52/L201–214（`date`/`setDate`/header）；`NaturalDateInput.vue`（可复用 date input + preset）；`calendar/date.ts`（`parseCalendarDate`/`calendarQuery`/锚点语义 §9.7）。
- **思路：** `CalendarToolbar` 标题改可点 button，popover 内嵌 `NaturalDateInput` 或裸 `Input type="date"`，选中后 emit `update:date`，父级写 URL + `controller.gotoDate`。`TimeView` 同样 popover + date input（`setDate` 已有）。复用 `NaturalDateInput`，不要新引 date-picker 依赖。

## 周视图下的日历视图左上角日期显示周数

- **现象：** 工具栏标题 = FC `useCalendarController().view.title`，locale 格式化，无「第 N 周」。`CalendarEngine` 未设 `titleFormat`。用户 `week_start`（ISO 1–7）→ `firstDay`。代码库无 ISO 周序 helper。仅 week 视图需定制。
- **位置：** `CalendarToolbar.vue` L33/L82–86（`title` 来自 FC）；`CalendarEngine.vue` L402–451（`calendarOptions`，无 `titleFormat`）；`types.ts` L79–82（`CalendarToolbarController.view.title`）；`lib/datetime.ts`（`weekStartToFirstDay`）。
- **思路：** 在 `CalendarToolbar`：`view === 'week'` 时用 `date` + `weekStart` 算「YYYY年M月第N周」（N = 该月内第几个 week_start 对齐周）；其它视图仍用 `controller.view.title`。或在 FC `titleFormat` 生成。i18n 模板。不要改 URL `date` 语义。
