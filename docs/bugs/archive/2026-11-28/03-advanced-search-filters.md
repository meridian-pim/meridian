# 03 · 高级搜索筛选布局与分类

状态：已完成

范围：**中**（工具栏锁高 + 筛选项分组，不是改搜索 API）。本批 1 条。GitLab **#31**。

主要文件：`frontend/src/views/app/SearchView.vue`、`frontend/src/components/search/SearchFilters.vue`、`frontend/src/locales/zh-CN.ts` / `en-US.ts`（分组标题）、`frontend/src/components/search/__tests__/searchFilters.spec.ts`（必要时 `search.spec.ts`）。

不要顺手改：`ContentToolbar` **全局默认**（会波及 Overview/Contacts/Trash/Admin）；[01](01-global-search-results.md) 的 Command / `CommandPaletteBody`；`SearchResults` / 后端 search；把 `TaskFilters`/`EventQuickFilters` 抽成共享巨组件；无需求时不要动 `urlState` / `api/search`。

## 怎么修

**同搜索页壳 + 筛控件，不必拆。** 主会话一次做完。不要并行改 `SearchView` 和 `SearchFilters`（同批串行即可）。

1. **（须串行 · 主会话）** `SearchView` 对 `ContentToolbar` 覆盖 class：对齐 `TasksView` / agenda `CalendarView` 的 `h-auto min-h-(--toolbar-height) … overflow-visible`，去掉固定 `h-(--toolbar-height)` + `overflow-x-auto` 造成的一行竖滚。
2. **（须串行 · 同上）** `SearchFilters`：根已是 `flex-wrap`，父级松绑后 wrap 才生效。按类别分组（类型 / 标签 / 时间 / 状态·完成 / 优先级），复用 `TaskFilters` / `EventQuickFilters` 的「标签 + 芯片/下拉」习惯与 i18n 风格；可选：搜索框一行、筛选第二行或可折叠（贴近待办 `filtersExpanded`）。
3. **（不必拆）** 补测布局/分组可见性；locale 加分组标题 key。
4. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改 Command 层。

修完跑：`pnpm test -- searchFilters`（及相关 search）。手工：`/app/search` 缩窄窗口 → 筛选应增高换行，无一行竖滚条；筛选项有分类。子代理不要 commit。

---

## 高级搜索页筛选一行竖滚且未分类

- **现象：** `/app/search` 顶栏把搜索框和全部筛选项塞进固定高度 `ContentToolbar`；宽不够时不增高，只剩约一行高 + 上下滚动。筛选项扁平一排，无分组。
- **位置：** `ContentToolbar` 默认 `h-(--toolbar-height)`（`3rem`）+ `overflow-x-auto`；`SearchView` **未**像待办/日历那样覆盖 `h-auto … overflow-visible`；`SearchFilters` 已 `flex-wrap` 但被父级锁高。契约：`urlState` / `serializeSearchQuery` 已对齐，本问题是壳层布局。参考：`TaskFilters`、`EventQuickFilters`；归档 `archive/2026-08-24/12-search.md`、`archive/2026-09-18/04-search-expand.md`。
- **思路：** 只松绑本页工具栏 + 给 `SearchFilters` 分组。不要改全局 `ContentToolbar` 默认，不要新造 Filter 框架。
