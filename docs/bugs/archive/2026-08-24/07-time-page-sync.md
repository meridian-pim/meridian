# 07 · 工时轴对齐日历条 + 进行中标示

状态：已完成

范围：**大**（时间页自绘块要抄齐 03/04 的视觉，再加进行中边框）。本批 1 条。

主要文件：`frontend/src/components/time/TimeRecordBlock.vue`、`frontend/src/components/time/TimeTimeline.vue`、`frontend/src/views/app/TimeView.vue`、`frontend/src/components/time/__tests__/timeTimeline.spec.ts`。

不要顺手改：`CalendarEventBar.vue` / `CalendarEngine.vue` / `fullcalendar-theme.css` 网格规则（[03](03-calendar-event-bar.md)、[04](04-draft-and-selection.md)）；`TimeReport.vue`；`TimeRecordEditor.vue`；`StartTimerButton.vue`；整文件 import `fullcalendar-theme.css`（会带上 fc 网格）。

## 怎么修

**须等 03**（条视觉定稿），**最好等 04**（描边 / 草稿浅色 token 定稿）再抄。不要 `import CalendarEventBar`（它吃 FullCalendar `EventContentArg`）。不要第三套块。

同批文件互相依赖，**不必拆**；若拆：先 `TimeRecordBlock` 外观，再 `TimeTimeline`/`TimeView` 把 `kind`、`selected`、`draft` 传进去。有在跑的子代理则先等待。

子代理 `model`：**`cursor-grok-4.6-xhigh`**。

修完跑：`timeTimeline.spec.ts`。子代理不要 commit。

---

## 工时页同步日历条更改，并为正在计时的记录加标注或边框

- **现象：** 工时轴用独立的 `TimeRecordBlock`，不用日历条。计划/实际已一列打包（计划 12% 底、实际更深），但：待办/计划没有虚线左条或符号；`TimeView.selected` / `draft` 不传回轴，拖选松手先清 `draft` 再开侧栏，编辑时轴上空白；块没有选中描边；已结束没有 past 档（进行中反而把填充从 42% 提到 55%）；块上只有截断标题，无多行时间/芯片/图标；标签只画有色竖条且工时路由**没加载** `fullcalendar-theme.css`，竖条宽度经常是 0；块上零 Tooltip；计划块 `pointer-events-none`。进行中只靠更实的填充，没有点、没有边框。
- **位置：** `TimeRecordBlock` 的 `fill` / 标题 / `.meridian-event-tag-bar` / `running`；`TimeTimeline` 的 `packed` computed（`packIntervals`；`event:` / `task:` 只当 pack key，不传 `kind`）；`TimeView.openCreateDraft`；顶栏 `TimerBar` 是另一套列表，不是轴上的块。
- **思路：** 日历条（03/04）定稿后，把同一套左条 class、多行、芯片/圆点、Tooltip 标配抄进 `TimeRecordBlock`。计划/待办加待办标示。选中用 04 的 inset 描边 token。已结束抄 past 档，不要靠把进行中填更实来反衬。进行中（`ended_at == null`）在 live 点之外再加边框/描边（本页特有）。芯片与 03 同一套；无色 outline；矮块改圆点。`packed` 补 `kind`、标签名、起止。`TimeView` 把 `selected` / `draft` 传进轴：松手到侧栏打开期间浅色条不能没。计划块若要悬停，放宽 `pointer-events-none`，点击仍不要 `emit('select')`。工时页用一小份 token 或等价 Tailwind，不要整份 fc 主题。`TimerBar` 可保留；轴上标示以块为准。不要改 `TimeRecordEditor.vue` / `TimeReport.vue` / `StartTimerButton.vue`。
