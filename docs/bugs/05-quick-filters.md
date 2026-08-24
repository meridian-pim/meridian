# 05 · 快速筛选：日程列表筛选 + 折叠红点

状态：已完成

范围：**中**（日程列表加筛选行 + 统一折叠模式）。本批 2 条。

主要文件：`frontend/src/views/app/CalendarView.vue`、`frontend/src/api/events.ts`、`frontend/src/components/tasks/TaskFilters.vue`（抽取复用或新建极薄 `EventQuickFilters.vue`）、`frontend/src/locales/zh-CN/calendar.ts`、`frontend/src/locales/en-US/calendar.ts`。

不要顺手改：`CalendarEngine.vue`/FullCalendar 配置（筛选在数据层）；`TaskFilters` 的 view Tab/sort preset/overdue（除非抽组件时被动重构）；侧栏 `CalendarCollectionNav` 可见性逻辑；`ContentToolbar.vue` 高度 token；`TaskList.vue` 分组折叠。

## 怎么修

**先 A 后 B，须串行**（B 的折叠壳要套在 A 的筛选行上）。

1. **（须串行 · 子代理 A）日程列表筛选**：
   - 仅在 `view === 'agenda'` 时在 `CalendarView` 的 toolbar 下加筛选行。
   - 复用 `TaskFilters` 里日历/标签 Dropdown 的 UI 与 toggle 逻辑（抽成共享块或复制最小子集）。不要把待办 view Tab/排序/overdue 硬塞给日历。
   - 扩展 `fetchEventOccurrences`/`EventListParams` 传 `calendars`、`tags_any`；`eventsQuery` queryKey 纳入 filters。服务端筛，不在 `calendarEvents` computed 里 `.filter()`。
   - 后端 `GET /events` 已支持 `calendars`、`tags_any`、`tags_all`、`tags_not`、`q`、`status`。
   - 文件：`CalendarView.vue`、`events.ts`、新 `EventQuickFilters.vue` 或内联。

2. **（须串行 · 子代理 B，等 A 完成）折叠 + 红点**：
   - 待办 `TaskFilters`：第二行包一层 `ref filtersExpanded`（默认 `false`）；工具栏右侧加 icon-only 按钮（`ListFilter` + 条件渲染 `span.size-1.5 rounded-full bg-danger` 当 `hasFilters`）。
   - 日程筛选同样套折叠壳（同一组件模式或共享 `CollapsibleQuickFilters`）。
   - 折叠时只显示 icon（与 Tab 同行），展开再渲染 Dropdown 行。
   - 文件：`TaskFilters.vue`、日程筛选组件。

3. 子代理 `model`：**`claude-4.6-opus-high-thinking`**。A 完成前不要开 B。

修完跑：`pnpm test -- taskFilters calendarView`（若有）。子代理不要 commit。

---

## 日程的列表视图支持和代办的列表视图一样的简单快速筛选功能

- **现象：** 待办 `TasksView` 工具栏有完整快速筛选——视图 Tab + 桌面端一行 Dropdown（日历/标签/优先级/排序）+ 只看逾期 + 清除筛选。日程列表（agenda = FullCalendar `listWeek`）只有 `CalendarToolbar`（翻页、今天、视图切换、显示待办开关），**无**日历/标签等快速筛选行。`eventsQuery` 只传 `start`/`end`，不调后端 `calendars`/`tags_any`。前端 API `EventListParams` 未暴露筛选字段。
- **位置：** `TaskFilters.vue` L417–579（桌面筛选行）；`urlState.ts`（`calendarIds`/`tags`/`priorities`/`overdue` → `taskApiQuery()`）；`CalendarView.vue`（无列表 filter 组件）；`api/events.ts`（`EventListParams` 仅 `start/end/cursor/limit`）；后端 `events.py` L54–59（已支持 `calendars`/`tags_any`/`status`）。
- **思路：** 仅 agenda 视图时在 toolbar 下加筛选行。复用 `TaskFilters` 日历/标签 Dropdown 逻辑（抽共享块或复制最小子集），不要整套 TaskFilters。扩展 `EventListParams` 传 `calendars`/`tags_any`。服务端筛选。

## 日程列表视图和代办视图的快速筛选功能支持折叠

- **现象：** 待办桌面端筛选行始终占第二行（`hidden md:flex`），无折叠。移动端用 `Sheet`+「筛选」按钮，不是折叠图标。无折叠态 localStorage，无小红点先例。
- **位置：** `TaskFilters.vue` L417–579（第二行始终可见）；`TaskFilters.hasFilters` L117–123（只控制「清除筛选」按钮）；`TasksView.hasActiveFilters` L249–257。
- **思路：** 在 `TaskFilters` 第二行包折叠层，`ref filtersExpanded` 默认 `false`。工具栏右侧加 icon-only 按钮（`ListFilter` 图标），`hasFilters` 时渲染 `span.size-1.5 rounded-full bg-danger` 小红点。日程筛选同样套折叠壳。不要全局 store 存折叠态（除非要跨会话记忆）。
