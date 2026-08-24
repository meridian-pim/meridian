# 03 · 日历条：待办标、多行、芯片、浮窗、已结束色

状态：已完成

范围：**中**（同一套 `CalendarEventBar` 模板 + 一档 past CSS）。本批 5 条。

主要文件：`frontend/src/components/calendar/CalendarEventBar.vue`、`frontend/src/components/calendar/__tests__/calendarEventBar.spec.ts`、`frontend/src/styles/fullcalendar-theme.css`（只动 past/completed opacity）、`frontend/src/lib/tags.ts`（芯片样式，无色也要能画）。

不要顺手改：拖拽松手后的 `unselect()` / 选中描边（[04](04-draft-and-selection.md)）；待办**列表行**（[05](05-list-tags-hover.md)）；`TimeRecordBlock.vue`（[07](07-time-page-sync.md) 等本批定稿再抄）；`EventDetails.vue` 详情芯片不要改成灰描边；`eventMinHeight` / 月视图密度；06 拖拽起止 overlay。

## 怎么修

同文件，**不必拆子代理**。主会话一次改条模板 + past CSS + 芯片 helper。日历 agenda（`listWeek`）没有独立行，和网格**共用**这根条，标题后芯片一并在这里做。

子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `TimeRecordBlock.vue`。

修完跑：`calendarEventBar.spec.ts`（待办标、多行顺序、无色芯片、短条仍单行/月视图仍标题）。子代理不要 commit。

---

## 日历视图的代办增加符号或标示

- **现象：** 待办已画在格子上（工具栏「显示待办」）。和日程的区别主要是左 3px 虚线（`meridian-event-bar-task`）。内容区没有方框、勾选或其它 glyph。悬停文案有「待办」。
- **位置：** `CalendarEventBar.vue` 的 `isTask`；`taskCalendar.ts` 的 `kind: 'task'`。归档 09 写过「小方框或虚线左条」，落地只做了虚线。
- **思路：** 在标题行加一个已有 lucide 小图标（与现成 `Bell`/`Lock` 一样 `size-3`），虚线左条可留。不要改 `taskToCalendarEvent` 的时间映射，不要动工具栏开关。

## 稍稍加深已结束事件的颜色

- **现象：** `.meridian-event-past` 与 completed 共用 `opacity: 0.85`，背景仍是日历色 12% mix。归档 05 已从 0.7 提到 0.85。用户还要再稍稍加深。
- **位置：** `fullcalendar-theme.css` 上述规则；`CalendarEngine.eventClass` 的 `info.isPast` / `completed`。
- **思路：** 只拧 past/completed 那一档，例如 `0.85 → ~0.9`，或 past 背景略高于 12%。不要动取消 0.5，不要按深浅主题分两套，不要再降低 12% 底。不要动 dragging 的 0.5。本文件其它 selected/highlighted 规则留给 [04](04-draft-and-selection.md)。

## 日历条改多行：标题 / 时间 / 标签 / 图标

- **现象：** 内容始终一行 `flex items-center`：`[live点] [time] [title] [#tag×2] [Bell] [Lock]`。`showMeta = !isMonth && !isShort` 时才写时间和 `#tag` 文案，铃/锁仍在标题行。周/日 `eventMinHeight` 桌面 22px，四行硬塞会被 overflow 裁掉。
- **位置：** `CalendarEventBar.vue` 模板；`CalendarEngine` 的 `eventMinHeight`、`displayEventEnd: false`。
- **思路：** `flex-1` 改成 `flex-col`：1 标题（live 点可留标题行）2 时间 3 标签 4 Bell/Lock。**保留 `showMeta` 门闩**：月/短条不要硬塞四行。不要为了四行去抬 `eventMinHeight`。不要把结束时间请回来（那是拖拽 overlay）。

## 标签彩条改成小圆角芯片；没色也显示；不够空间则圆点

- **现象：** 右侧 3px 竖条只画**有色**标签（`visibleTagColors` 跳过没色）。条内最多两个灰色 `#name`，不是详情那种芯片。没色标签在条上等于不存在。
- **位置：** `CalendarEventBar.vue` 的 `tagColors` / `visibleTags`；`lib/tags.ts` 的 `visibleTagColors`、`tagBadgeStyle`（没色返回 `undefined` → 详情走 secondary 实心底，**也还不是灰描边**）。详情：`EventDetails.vue` 的 `Badge` + `tagBadgeStyle`。
- **思路：** 第三行用现成 `Badge` + `tagBadgeStyle` / `useTagColors().colorFor`。没色用 `variant="outline"` 灰边，**不要先改详情页**。放不下 pill 时每个标签一个小圆点（有色用该色，没色灰）。**删掉条上右侧 `.meridian-event-tag-bar` 循环**。不要新建 TagChip 组件（四处 class 若复制超过十行再抽）。不要改 `visibleTagColors` 语义（`TimeRecordBlock` 还在用，[07](07-time-page-sync.md) 再换）。不要删 CSS 里的 `.meridian-event-tag-bar` 规则。

## 日历网格悬停浮窗：更多信息并美化

- **现象：** 已有 `Tooltip`：标题、待办、时间/全天、日历名、`#tags`、状态。没有地点、没有描述、没有 `line-clamp`。默认反色小条。`CalendarEvent` 没有 `location` / `description`；occurrence 序列化读了 description 但没放进 `EventOccurrenceOut`。
- **位置：** `CalendarEventBar.vue` 的 Tooltip；`occurrence.ts` / `taskCalendar.ts` / `types.ts`；`HoverCard` 已装未用。
- **思路：** 把 `location` 填进 extendedProps，浮窗 `truncate` / `line-clamp-2`。描述本批可以不做（要做才动 schema）。美化：给这条 `TooltipContent` 加宽/多行 class，或改用现成 `HoverCard`（`components/ui/hover-card`），不要新浮窗组件。不要改全局 `TooltipContent.vue` 默认主题（侧栏折叠按钮等会跟着变）。拖/缩放时继续禁用浮窗。不要把 `EventQuickAdd.vue` 请回来。
