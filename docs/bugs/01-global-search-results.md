# 01 · 全局搜索结果不显示

状态：已完成

范围：**中**（shadcn Command 客户端过滤与异步挂载不同步）。本批 1 条。GitLab **#32**。

主要文件：`frontend/src/components/ui/command/Command.vue`；视情况 `CommandGroup.vue` / `CommandItem.vue`；`frontend/src/components/shell/CommandPaletteBody.vue`（仅当选「结果区关过滤」）；`frontend/src/components/shell/__tests__/commandPalette.spec.ts`。

不要顺手改：[03](03-advanced-search-filters.md) 的 `SearchView` / `SearchFilters` / `urlState`；`AppTopbar` 打开/焦点；导航·新建·主题本地组；后端 `domain/search`；`hitTo`；[02](02-readonly-event-lock-icon.md) 日历条；[04](04-overlay-second-edit-500.md) overlay 写路径。

## 怎么修

**同 Command 过滤层，不必拆。** 主会话一次做完。不要并行改 `Command.vue` 和 `CommandPaletteBody.vue`。

1. **（须串行 · 主会话）** `Command.vue` 的 `filterItems` 目前只 `watch(filterState.search)`。异步 `fetchSearch` 挂上的 `CommandItem` 进了 `allItems`，但 `filtered.groups` 不更新 → `CommandGroup` `:hidden`。在 item/group 注册变化后重跑 `filterItems`（watch `allItems` size / 注册回调），或给远程结果路径关客户端过滤（本仓库无上游 `shouldFilter`，需自加或结果区不依赖 `filtered.groups`）。
2. **（不必拆）** `CommandPaletteBody` 已有 `` `${search} ${hitKey} ${title}` `` 骗 `contains` 的变通可保留给本地导航/动作；不要新建第二套面板、不要再叠一层 debounce。
3. **（不必拆）** 补测：`commandPalette.spec.ts` 断言 debounce 后命中**可见**，勿依赖再删一字才闪现。
4. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改高级搜索页。

修完跑：`pnpm test -- commandPalette`。手工：顶栏/`/`/`⌘K` 输入能命中的词 → 结果组应立刻可见，不必删字。子代理不要 commit。

---

## 全局搜索搜索出结果后不能正常显示

- **现象：** 命令面板有查询且 `fetchSearch` 已返回命中时，结果分组在 DOM 里却被 `CommandGroup` 藏住；删一字触发 `filterState.search` 变化 → `filterItems()` 才写入 `filtered.groups`，结果闪一下；debounce 后再拉/重挂又藏起。
- **位置：** `AppTopbar` → `CommandPalette` → `CommandPaletteBody`（`paletteQuery` / `resultGroups` / debounce 300ms）；`Command.vue` `filterItems` + 仅 watch search；`CommandItem` 先渲染进 `allItems`；`CommandGroup.isRender` 有 search 时必须 `filtered.groups.has(id)`。契约：归档 `archive/2026-08-21/01-search-command-palette.md`、`docs/11-ui-design.md` §5.1 / §12.1。高级搜索页不走这套过滤。
- **思路：** 修共用 Command 过滤与异步注册的同步。复用现有 `contains` / Body 的 value 拼 query。不要新面板、不要动 Search API。
