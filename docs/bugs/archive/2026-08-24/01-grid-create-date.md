# 01 · 格子创建：日期错、全天行、直接侧栏

范围：**中**（日历页内聚）。本批 3 条。真 bug 优先。

主要文件：`CalendarView.vue`、`CalendarEngine.vue`、`eventPatch.ts`、`EventQuickAdd.vue`。

不要顺手改：日程条样子（[05](05-event-bar.md)）、拖拽撤回（[06](06-drag-undo-times.md)）、日历上画待办（[09](09-calendar-tasks.md)）。

相关：`eventTime.ts`（`formatEventWhen` / `exclusiveEndToInclusive`）、`occurrence.ts`、`lib/datetime.ts`（`eventDayKey`）。

## 怎么修

同文件，**不必拆子代理**。主会话一次做完。修完跑 `eventPatch` / engine / CalendarView 相关测试。

---

## 月/周点全天格，落到错的一天

- **现象：** 月/周点某日全天，落到别的一天；结束日甚至早于开始（例：8 月 21 日 – 8 月 20 日）。widget 再偏一天。
- **位置：** 三条换算合同不一致。`fcRangeToTimeFields` 把 `slice(0,10)` 当开区间给 API；`fcRangeToFormTimes` 再收成闭区间；`formatEventWhen` **无条件**对全天 end 减一天，且 end 走裸 `slice(0,10)`、start 走时区。`start === end` 或 UTC 瞬间（上海全天 21 日是 `20T16:00Z`–`21T16:00Z`）就会变成 21–20。画格子：`occurrenceToCalendarEvent` 对全天用 `eventDayKey(..., true, 'UTC')`，DATE 存成 UTC 瞬间会画到前一天。没有「12 日映射成 21 日」的硬编码；看错日是这套开闭区间 + UTC 前缀。
- **思路：** 全天只传 `YYYY-MM-DD`。开区间 DTEND 只在写 API 时 +1 天，展示和表单用闭区间，**不要**对已经是闭区间的再减一天。`formatEventWhen` / `fcRangeTo*` / `eventDayKey` 用同一套（用户 `default_tzid`，全天不要 UTC）。点格子只用选区 `startStr`/`endStr`，不要回落 URL `date`。补夹具：点 12 日 → 表单 12–12、API DTEND=13；UTC 瞬间不要画成 21–20。

## 周视图没有全天事件时全天行消失

- **现象：** 这周没有全天事件时，最上方全天一行不好点（或看起来没了）。
- **位置：** `CalendarEngine` 已 `allDaySlot: true`（周/日选项开着）。空数据时行高可能收成几乎 0。
- **思路：** 先确认是真藏了还是高度塌了。槽必须在，空的时候高度=一行事件（约 22px，§9.3）。CSS 钉 all-day 行 `min-height`，不要塞假事件。

## 拖/点格子不要小窗，直接开侧栏

- **现象：** 选区松手弹出 `EventQuickAdd` Popover。
- **位置：** `CalendarView.onSelect` → `quickOpen = true`；模板里两处 `EventQuickAdd`。
- **思路：** `onSelect` 关预览/详情后走 `openCreate(fcRangeToFormTimes(...), true)`，把选区写进 `editorDefaults`。不要再开 Popover。快捷层组件可以留着给别的入口，格子路径不要用。本批做完侧栏仍是现在的 `ResponsiveDetailPanel`；未保存守卫是 [03](03-sidebar-unsaved.md)。
