# 04 · 拖新建浅色草稿 + 网格选中描边

状态：已完成

范围：**中**（同一套 View + Engine + selected CSS）。本批 2 条。

主要文件：`frontend/src/views/app/CalendarView.vue`、`frontend/src/components/calendar/CalendarEngine.vue`、`frontend/src/styles/fullcalendar-theme.css`（selected / 新描边 class）、`frontend/src/components/calendar/__tests__/calendarView.spec.ts`。待办条要对上 id 时才动 `taskCalendar.ts` / `types.ts`。

不要顺手改：条上多行/芯片（[03](03-calendar-event-bar.md) 应已完成）；列表行描边（[05](05-list-tags-hover.md)）；联系人描边（[06](06-contacts-row.md)）；搜索深链 `meridian-event-highlighted` 的 scroll/动画；`eventTime.ts` 开闭区间。

## 怎么修

**须串行：等 03 改完 `fullcalendar-theme.css` 的 past 再动本文件的 selected。** 两条同批、同文件，**不必拆子代理**。先钉住拖选浅色，再加侧栏当前项描边，避免两套都叫 selected。

子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `TimeTimeline.vue`。

修完跑：`calendarView.spec.ts`（松手后选区仍在、关侧栏才 unselect；打开详情条上有描边 class）。子代理不要 commit。

---

## 编辑时拖拽出的日程浅色显示（不要隐藏）

- **现象：** 拖/点格子松手会开侧栏新建，同时立刻 `engineRef.unselect()`，`selectMirror` 条被清掉，编辑时格子上什么都没有。拖的过程中镜像是有的。没有往 `calendarEvents` 插草稿事件。`selectRange()` 引擎里有，`CalendarView` 从未调用。未设 `unselectAuto: false`。现有 `.meridian-event-selected` 是**实心 brand + 反色字**，若只保留选区不改样式，草稿会变成整块实心，和「浅色」相反。
- **位置：** `CalendarView.onSelect`（`openCreate` 之后 `unselect()`）；`CalendarEngine`：`selectMirror: true`、`unselect()`、`selectRange()`；`fullcalendar-theme.css`：`.meridian-event-selected`。
- **思路：** `onSelect` 不要马上 `unselect()`；用已有 `selectRange` 把选区钉住。引擎 `unselectAuto: false`（或 `unselectCancel` 盖住侧栏）。关掉/保存时再 `unselect()`。把 `.meridian-event-selected` 改成浅底（接近 12% 日历色），不要实心 brand。不要新建 draft 事件类型，不要把 `EventQuickAdd.vue` 请回来。

## 网格上打开详情/编辑时对应条加描边

- **现象：** 点条打开详情/编辑时格子上**没有**描边。`meridian-event-highlighted` 只给搜索深链（inset 2px + 动画 + scrollIntoView）；`openOccurrenceDetails` 还会 `clearEventHighlight()`。`meridian-event-selected` 只表示日期选区。待办 `taskToCalendarEvent` 没有 highlighted/selected。没有「侧栏当前项」标志。
- **位置：** `CalendarView` 的 `highlightedOccurrenceId` / `detailOcc` / `openTaskPanel`；`CalendarEngine.eventClass`；引擎底部 / 主题 CSS 的 highlighted。
- **思路：** **不要复用 `highlighted`。** 给 `CalendarEvent` 加 `selected`（或等价 extendedProp），用当前详情/编辑器 id 对上（事件 `occurrenceEventId`，待办 `taskCalendarEventId`）。`eventClass` 加不带动画的 inset 描边 class，样式可抄 highlighted 的 `box-shadow: inset 0 0 0 2px`，不要用实心填充。打开详情时**设** selected，不要为了开详情清掉深链除非必要。列表/联系人描边不在本批。
