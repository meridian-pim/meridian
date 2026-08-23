# 09 · 日历上显示待办

范围：**中**。本批 1 条。依赖 [01](01-grid-create-date.md) 的日期换算。

主要文件：`CalendarView.vue`、`CalendarEngine.vue`、`CalendarToolbar.vue`、`api/tasks.ts`、`occurrence.ts`（或新建 `taskToCalendarEvent`）。

不要顺手改：日程条视觉细节（[05](05-event-bar.md) 应已能画标签条——待办复用同一条）、点格子创建（01）。

## 怎么修

不必拆子代理。先映射函数 + 开关，再接到引擎。

---

## 日历视图可开关显示待办，默认关

- **现象：** 网格只画 VEVENT。有时段的待办和全天待办都不在日历上。
- **位置：** `eventsQuery` → `calendarEvents`。工具栏没有待办开关。
- **思路：** 工具栏右上角开关「显示待办」，默认关，记 `localStorage`。打开后按当前可见日历窗口拉 `fetchTasks`，过滤侧栏勾选的集合。
  - 全天 / 无时刻 / 只有 due 日期 → 全天槽
  - 有开始–结束时刻 → 对应时段
  - 点待办开待办详情/编辑（[03](03-sidebar-unsaved.md) 那块侧栏），不要当事件
  - 复用 `CalendarEventBar`；可加一个小方框或虚线左条区分待办
  - 已完成用 [05](05-event-bar.md) 的 completed 色
  - 日期必须走 01 同一套 `eventDayKey` / DATE，避免再出现 12 日写成 21 日
