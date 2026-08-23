# 07 · 刷新时冻住界面

范围：**大**（共用 `RefreshingFrame`，日历轮询、待办完成、搜索换词都会走到）。本批 3 条。

主要文件：`RefreshingFrame.vue`、`CalendarView.vue`、`TaskList.vue`、`SearchView.vue`、`lib/query.ts`。

不要顺手改：日历首屏骨架（[15](15-calendar-remaining.md)）、联系人筛选闪骨架（[13](13-contacts-list-and-form.md)）。

---

## 每 60 秒和切回窗口时日历变淡且点不动

- **现象：** 正在点事件或拖时长时被冻住，像卡死。
- **位置：** `refetchInterval: 60_000` + `refetchOnWindowFocus`；`RefreshingFrame` 在 `refreshing` 时 `pointer-events-none opacity-60`。`eventsRefreshing = isFetching && !isPending`。
- **思路：** §7.6 的就地淡化是给「翻月 / 换筛选」用的，不是后台轮询。拆两种刷新：用户换了 queryKey（视图、日期、日历筛选）才淡化+禁点；轮询和 window focus 静默换数据，不禁点、不降透明度（或只给极淡、可点）。日历 60 秒轮询保留（§11.6）。

## 勾选完成后整表变淡，无法连续完成

- **现象：** 勾一个后整表 `opacity-60`，点下一行没反应。
- **位置：** 完成 mutation `onSettled` → `invalidateQueries`，`isFetching` 套上同一层 `RefreshingFrame`。
- **思路：** 完成走乐观更新，invalidate 当后台刷新（同上，不禁点）。不要为单行 checkbox 锁整表。失败再回滚那一行。

## 换检索词时先淡化展示上一轮结果

- **现象：** 搜完 A 再搜 B，B 返回前仍显示 A 且点不了，像卡死或像 B 的结果。
- **位置：** `placeholderData: keepPreviousData` + `refreshing = isFetching && hasHits`。
- **思路：** 搜索换 `q` 时不要 `keepPreviousData`（或只在改 kinds/tags、q 不变时保留）。有新查询进行中显示与结果同几何的骨架，或明确「正在搜索…」空态。不要把上一轮结果点禁。
