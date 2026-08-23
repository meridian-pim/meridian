# 03 · 今日概览与搜索芯片

范围：**小**（几个独立组件，互不抢文件）。本批 5 条。

主要文件：`OverviewView.vue`、`SearchFilters.vue`、`SearchView.vue`、`SearchResults.vue`。

不要顺手改：命令面板接搜索 API（[01](01-search-command-palette.md)）、日历深链 UTC 日期（[15](15-calendar-remaining.md)）。

---

## 「今日」不展示逾期待办和无日期待办

- **现象：** 昨天到期的任务完全不出现；没写日期的也不出现。今天没有、明天有时标题变成「明日待办」。
- **位置：** `OverviewView` 用 `dayBoundsIso(today, tz, 3)`，无日期 `dayKey === null` 被丢掉。任务页 Today 会把逾期算进去。
- **思路：** 今日列与任务页 `inTodayWindow` 对齐：逾期 + 今天到期。无日期可放在今日底部「没有截止日期」或不上今日（二选一，与任务页一致）。标题只在「今天确实没有、但窗口里有明天」时才改，不要把逾期藏掉再改标题。

## 搜索类型芯片点谁关谁

- **现象：** 默认三个都是 outline。点「事件」后事件变灰，待办/联系人变实心，结果里没有事件。
- **位置：** `SearchFilters.toggleKind`：`kinds.length === 0` 表示全部，点一类会 add 另外两类。选中样式还要求 `kinds.length > 0`。
- **思路：** 空 = 全部，三个都是选中态（`aria-pressed=true`）。点一类变成「只要这一类」（`kinds = [that]`），再点已选的那一类回到全部。不要用「点谁排除谁」。补测试。

## 只勾类型、不输入关键词时筛选无效

- **现象：** URL 变了，页面仍停在「输入关键词…」，不发请求。
- **位置：** `SearchView` 的 `enabled` / 空态只看 `q` 和 `tags`。
- **思路：** `kinds` 非空也算有条件。空 `q` + 只要事件 = 列出最近事件（沿用搜索 API 默认排序）。空 `q` 且种类仍是「全部」才显示引导空态。

## 搜索页按 `/` 会打开命令面板

- **现象：** 已经在搜索页，空态还提示 `/`，按下焦点离开输入框。
- **位置：** 搜索页没有覆盖 `commandSlash`；输入框无 autofocus。
- **思路：** 进入搜索页 autofocus 输入框。输入框已聚焦时 `/` 按 §12.1 本来就不触发全局快捷键。空态主按钮改成聚焦输入，不要跳日历。

## 搜索结果时间没用用户时区

- **现象：** 同一条事件在今日页和搜索页时间不一致。
- **位置：** `SearchResults.whenOf` 的 `Intl.DateTimeFormat` 没传 `timeZone`。
- **思路：** 与今日页一样传入 `auth.user.default_tzid`。回收站 `formatDeletedAt` 同样补上（文件近、顺手一并改）。
