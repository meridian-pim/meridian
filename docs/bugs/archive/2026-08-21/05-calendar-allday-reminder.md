# 05 · 日历全天、提醒范围、全天开关

范围：**中**（选区换算 + PATCH 字段 + 输入 type 切换）。本批 3 条。

主要文件：`CalendarView.vue`、`EventEditor.vue`、`EventEditorFields.vue`、`eventPatch.ts`。

不要顺手改：时区两套账（[10](10-calendar-draft-timezone.md)）、快捷层不显示选区（[11](11-calendar-quick-create.md)）。

---

## 全天「更多选项」会多出一天

- **现象：** 月/周全天格点一天再点「更多选项」，结束日期变成第二天，保存成两天。快捷保存则是一天。
- **位置：** FullCalendar 全天 `end` 已是开区间。`openFromQuickMore` 把 `selected.end.slice(0, 10)` 原样塞进表单；保存再 `inclusiveEndToExclusive` 加一天。`saveQuick` 走 `fcRangeToTimeFields`，不再加一天。
- **思路：** 两条路径共用 `fcRangeToTimeFields`（或同一套「开区间 → 表单闭区间」）。表单展示、保存、快捷保存对全天 DTEND 的约定必须一致。补选一天 / 选两天两条测试。

## 重复事件改提醒，默认「仅此次」假装保存成功

- **现象：** 改提醒 → 保存 → 范围框默认「仅此次」→ Toast 已保存，再打开提醒没变。
- **位置：** `buildEventPatch`：`reminderAllowed = scope !== 'this'`，`this` 时不带 `reminder_minutes`。编辑器无提示。
- **思路：** 用户动过提醒时，禁止默默丢掉：要么「仅此次」也发提醒（若后端支持例外 VALARM），要么范围框禁用「仅此次」并说明「提醒只能改此次及以后 / 全部」，要么保存前改默认范围为能带上提醒的那档。成功 Toast 只能在 PATCH 真的含该字段之后。改测试里 *does not send reminder_minutes for this-instance* 的预期，避免假绿。

## 切换「全天」后开始/结束框被清空

- **现象：** 打开全天，日期框空白；关掉全天，时间框空白。保存仍可能用内存里的旧字符串。
- **位置：** `Switch` 只改 `form.allDay`。`Input` 的 `type` 在 `date` 与 `datetime-local` 间切换，值格式互不合法。
- **思路：** 切全天时把值改写成对应格式：`YYYY-MM-DDTHH:mm` → 取日期；`YYYY-MM-DD` → 补默认时刻（当天 09:00–10:00 或原时段的钟点）。不要只改 type。
