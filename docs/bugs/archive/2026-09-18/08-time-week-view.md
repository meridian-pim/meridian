# 08 · 工时视图支持周视图

状态：已完成

范围：**大**（时间轴多列渲染 + 导航模式切换）。本批 1 条。

主要文件：`frontend/src/views/app/TimeView.vue`、`frontend/src/components/time/TimeTimeline.vue`、`frontend/src/components/time/__tests__/timeTimeline.spec.ts`、`frontend/src/locales/zh-CN/time.ts`、`frontend/src/locales/en-US/time.ts`。

不要顺手改：`TimeRecordEditor.vue`/`TimerBar.vue`（仍可按选中日编辑）；`CalendarView.vue`/`CalendarEngine.vue`；后端 time API（已接受任意 `start/end` 窗口）；`TimeRecordBlock.vue`（块渲染不变，只是多列排布）。

## 怎么修

**须等 [06](06-toolbar-date-nav.md)**（TimeView 工具栏定稿后再加周模式切换）。文件互相依赖，**不必拆**。

1. `TimeView.vue`：增 `rangeMode: 'day' | 'week'`（URL query `range` 或本地 ref）；`bounds` 按模式算 1/7 天（`dayBoundsIso(weekStartYmd, tz, 7)`）；prev/next/today 按周步进；工具栏加日/周切换按钮。
2. `TimeTimeline.vue`：增 `mode`/`days`/`weekStartMs` 或接受 `dayStarts: number[]` 渲染多列；复用 `TimeRecordBlock`、`packIntervals`、`clip`。周模式下每列一天，列宽 `1/7`，列内仍 24h 轴。
3. 导航：顶栏改「上一周/下一周」+ 周区间标题；「今天」滚到含今天的周。
4. 复用 `dayBoundsIso`、`addDaysYmd`、`weekStartToFirstDay`、`CalendarView` 的 `weekStart` 取值方式。
5. i18n：`time.ts` 加 `prev`/`next` 周文案 + 周模式标签。
6. `TimeReport`：可保持「当前选中窗口合计」，不需特殊处理。

修完跑：`pnpm test -- timeTimeline`。子代理不要 commit。

---

## 工时视图支持周视图

- **现象：** 仅单日：URL `?date=YYYY-MM-DD`（缺省今天），`dayBoundsIso(date, tz, days=1)` 定窗口。顶栏 `ChevronLeft/Right` → `addDaysYmd(±1)`，「今天」跳回今天，无周/日切换。`TimeTimeline` 单轴 24h（`PX_PER_HOUR = 56`，`DAY_MS`），`dayStartMs` 一个锚点；块用 `clip()` 裁在 `[dayStartMs, dayStartMs+DAY_MS)`。
- **位置：** `TimeView.vue` L42–45（`date`）、L47（`bounds`）、L60–88（三处 query）、L201–233（顶栏）；`TimeTimeline.vue`（单列轴）；`TimeReport.vue`（单日 summary）；`locales/zh-CN/time.ts`（只有前/后一天文案）。
- **思路：** `TimeView` 增 `rangeMode`（`'day' | 'week'`），bounds 按模式算 1/7 天。`TimeTimeline` 增多列渲染（7 列窄日轴，每列 24h，`packIntervals` 按列独立）。复用 `dayBoundsIso`/`addDaysYmd`/`weekStartToFirstDay`。导航按周步进。不要用 FullCalendar，不要把周视图塞进 `CalendarEngine`。可选 `lib/datetime.ts` 增 `weekBoundsIso` helper。
