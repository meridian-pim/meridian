# 12 · 顶栏全局搜索、高级搜索筛选

范围：**大**。本批 3 条。

主要文件：`AppTopbar.vue`、`CommandPaletteBody.vue`、`SearchView.vue`、`SearchFilters.vue`、`components/search/urlState.ts`、`api/search.ts`、`src/meridian/api/v1/search.py`、`src/meridian/domain/search/`。

不要顺手改：`SmartTextInput` 的 `#`（[02](02-smart-text-trigger.md)）、待办排序（[13](13-task-sort-presets.md)）。

## 怎么修

1. **并行 A：** 顶栏输入真正打到全局搜索（命令面板 `fetchSearch` 或跳 `/app/search?q=`）。文件：`AppTopbar` / `CommandPaletteBody`。
2. **并行 B：** 高级搜索标签下拉可搜。文件：`SearchFilters.vue`。
3. **串行 C（等 B 别抢 SearchFilters）：** 时间段、完成、优先级、比较符。需要的话先扩 search API，再接线。

A 和 B 可同时开。C 单独一批子代理，不要和 B 同时改 `SearchFilters`。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 顶栏搜索框也要能全局搜

- **现象：** 框上写着「搜索事件、待办、联系人」。输入会打开命令面板，但不保证按内容搜；用户期望打字就是全局搜。
- **位置：** `AppTopbar.onTopQuery` → `openCommandPalette(value)`。面板里已有 `fetchSearch`（旧 01 修过），顶栏和面板查询可能没对上 `commandQuery`。
- **思路：** 顶栏输入 = 同一套全局搜索。空查询仍是导航/动作。有字就搜资源，点结果走 `hitTo`。不要再做第三套搜索。

## 高级搜索的标签框要能搜标签

- **现象：** 标签是一长串勾选，标签多了找不到。
- **位置：** `SearchFilters` 的 `DropdownMenuCheckboxItem`，没有过滤输入。
- **思路：** 下拉顶部加过滤框，按显示名/name 过滤。已选的留在上面。不要一次加载新 API（`fetchTags` 已有全表）。

## 时间段、完成、优先级；按段比较

- **现象：** 高级搜索页只发 `q` / kinds / `tags_any`。没有时间段、完成、优先级控件，也没有大于/小于/等于/区间。
- **位置：** `SearchView` / `urlState.ts`。后端 `GET /search` 已有 `start`/`end`/`status`/`priority`（精确整数）。`q` 语法已有 `before:` / `after:` / `is:done` / `is:todo`（空态有提示），UI 没控件。
- **思路：** 高级搜索加控件：时间、完成、优先级。比较符 `>` `<` `=` `a…b`。能映射到现有 `start`/`end`/`status` 就不要再发明前缀。区间用 from/to。优先级用待办档位，不要只收精确 0–9。URL 可序列化。空态那句语法提示可以留着当捷径。
