# 04 · 搜索扩展：全局搜索修复 + 高级搜索工时

状态：已完成

范围：**大**（后端加 kind + 前端两处接线 + OpenAPI 重新生成）。本批 2 条。

主要文件：`src/meridian/domain/search/repository.py`、`src/meridian/domain/search/schemas.py`、`src/meridian/domain/search/service.py`、`src/meridian/api/v1/search.py`、`src/meridian/api/schemas/misc.py`、`frontend/src/components/shell/AppTopbar.vue`、`frontend/src/components/shell/CommandPaletteBody.vue`、`frontend/src/components/search/SearchFilters.vue`、`frontend/src/components/search/SearchResults.vue`、`frontend/src/components/search/urlState.ts`、`frontend/src/components/search/hitTo.ts`、`frontend/src/api/generated/schema.d.ts`。

不要顺手改：`TimeReport.vue`（报表本地 filter）；`TimeTimeline.vue`/`TimeRecordBlock.vue`（轴渲染）；`SmartTextInput` 的 `@` 补全；联系人列表 `ContactsView` 本地 `q`。

## 怎么修

**先串行后端，再并行前端两处。**

1. **（串行 · 子代理 A）后端 + OpenAPI**：
   - `domain/search/schemas.py`：加 `KIND_TIME_RECORD = 'time_record'`、扩 `SEARCH_KINDS`。
   - `repository.py`：`_time_record_select`（`description`/`linked_summary` ILIKE 或 trgm；`started_at` 映射 `instance_start`）。
   - `service.py`：`_group_hits` 加 `time_records` 分组。
   - `misc.py`：`ResourceKind` 加 `time_record`；`SearchOut` 加 `time_records` 字段。
   - 跑 `scripts/gen-api-types.sh` 重新生成 `schema.d.ts`。
   - 跑后端搜索相关测试。

2. **（可并行，2 路，等步骤 1 完成后）**：
   - **子代理 B**（顶栏/面板）：`AppTopbar.vue` 补 `@focus`/`@click` 打开面板；`CommandPaletteBody.vue` 结果加第四组 `time_records`；`hitTo.ts` 加工时深链（`app-time?date=&id=`）。
   - **子代理 C**（高级搜索页）：`urlState.ts` 的 `SEARCH_KINDS` 加 `time_record`；`SearchFilters.vue` 加「工时」类型芯片；`SearchView.vue` merge 加 `time_records`；`SearchResults.vue` 加第四组 section。

3. 子代理 `model`：**`claude-4.6-opus-high-thinking`**。不要同时改 `CommandPaletteBody` 和 `SearchFilters`（步骤 2 已并行分开）。

修完跑：后端搜索测试 + `pnpm test -- commandPalette search`。子代理不要 commit。

---

## 页面上方全局搜索不能真正搜索代办、日历、联系人、工时

- **现象：** 顶栏搜索是「假输入框」，`@input` → `openCommandPalette(value)`，但**无 `@click`/`@focus`**，纯点击不打开面板，须打字或按 `/`/`⌘K`。命令面板 `CommandPaletteBody` debounce 300ms 后调 `fetchSearch({ q, limit: 12 })`，结果只读 `events`/`tasks`/`contacts` 三组。后端 `GET /api/v1/search` 已覆盖三类。工时全栈未纳入搜索：`ResourceKind` 仅 `"event" | "task" | "contact"`。
- **位置：** `AppTopbar.vue`（`onTopQuery` → `ui.openCommandPalette`，只 `@input` 无 `@click`）；`CommandPaletteBody.vue`（`paletteQuery`、`groupMeta`、`kindIcon`，只 3 种 kind）；`hitTo.ts`（无工时路由）；`domain/search/{schemas,repository,service}.py`（3 类分组）；`misc.py`（`ResourceKind`/`SearchOut`）。
- **思路：** 顶栏补 `@focus`/`@click` 打开面板（复用 `openCommandPalette`）。后端加工时 kind（见怎么修步骤 1）。前端面板 + `hitTo` 接新 kind。不要第三套搜索逻辑。

## 高级搜索不支持搜索工时

- **现象：** `/app/search` 页 `SearchView` 结果只 merge `events`/`tasks`/`contacts`。`SearchFilters` 类型芯片来自 `SEARCH_KINDS = ['event','task','contact']`。`SearchResults` 三个 section。后端响应 `SearchOut` 无工时字段。
- **位置：** `SearchView.vue`（`mergeHits` 仅三类）；`SearchFilters.vue` + `urlState.ts`（`SEARCH_KINDS`，无 `time_record`）；`SearchResults.vue`（三组 section）；`domain/search/repository.py`（`_kind_selects` 无工时分支）。
- **思路：** 后端 `_time_record_select` 搜 `description`/`linked_summary`（ILIKE/trgm）。前端 `urlState.SEARCH_KINDS` + `SearchFilters` 加「工时」芯片。`SearchView` merge + `SearchResults` 加第四组。`hitTo` → `app-time`。不要用 `fetchTimeRecords` 冒充全文搜。
