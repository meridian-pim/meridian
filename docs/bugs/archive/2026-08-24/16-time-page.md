# 16 · 计时：计划实际合并、报表搜索、侧栏

范围：**中**。本批 3 条。依赖 [03](03-sidebar-unsaved.md) 的单侧栏。

主要文件：`TimeTimeline.vue`、`TimeRecordBlock.vue`、`TimeView.vue`、`TimeRecordEditor.vue`、`TimeReport.vue`、`ResponsiveDetailPanel.vue`（只接线）。

不要顺手改：顶上「描述 + 开始」输入框（[04](04-nav-and-quickadd.md) 应已删）、`SmartTextInput`（02）。

## 怎么修

**两路并行：**

1. 时间轴：计划/实际并到一列，颜色（计划=日历条那套标签色+日历底；实际更深）。文件：`TimeTimeline` / `TimeRecordBlock`。
2. 报表搜索。文件：`TimeReport.vue`。

侧栏：和 1 抢 `TimeView.vue`，**等 1 或由做 1 的人顺手**把 `TimeRecordEditor` 从 Dialog 挪进页面那块 `ResponsiveDetailPanel`。不要第三路同时改 `TimeView`。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 计划栏太空，和实际并排合成一列

- **现象：** 左计划、右实际两列，计划经常是空荡的浅灰块。
- **位置：** `TimeTimeline` 两个 `border-l` 列。计划 `bg-surface-sunken text-content-muted`；实际 `TimeRecordBlock` 的 `bg-brand/15`。
- **思路：** 合成一列时间轴，计划和实际并排（同一时段各占一半宽，或实际叠在计划上，选定一种）。计划：现在实际那种蓝，但跟日历条一样支持标签色 + 日历背景色（12% 那种）。实际：更深的实色（同一色相、更低透明度或更高 L 对比）。不要再留一整列空白计划槽。

## 报表页能搜索

- **现象：** `TimeReport` 只能看当前区间汇总，不能按字滤。
- **位置：** `TimeReport.vue`。
- **思路：** 一个搜索框滤描述 / 关联标题 / 标签。先前端滤当前已加载数据；数据量大再加 API，本批不必。

## 新建和详情改成侧栏

- **现象：** 计时新建/详情是 Dialog，和事件/待办侧栏不是一套。时间轴上拖一段会立刻 `POST`，不打开编辑器。
- **位置：** `TimeRecordEditor` Dialog；`TimeView` 的 `create.mutate`；`TimerBar` 开始也是直接 POST。
- **思路：** 与日历/待办同一块 `ResponsiveDetailPanel`。点块开详情；拖出选区或顶栏「开始计时」打开新建侧栏（不要先静默建一条再改）。关闭关整栏，脏了走 [03](03-sidebar-unsaved.md)。不要底部 sheet。
