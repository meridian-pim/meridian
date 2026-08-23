# 07 · 复制：A→B 或 A→A，然后打开编辑

范围：**中**。本批 1 条。

主要文件：`CalendarView.vue`（`openCopy` / `confirmCopy`）、`zh-CN/calendar.ts`、`en-US/calendar.ts`、`src/meridian/api/v1/events.py`（summary 文案）、`EventDetails.vue` / 预览菜单。

不要顺手改：侧栏互斥（[03](03-sidebar-unsaved.md) 应已完成——复制后开的是那块侧栏）。

## 怎么修

不必拆子代理。后端 `copy_to_calendar` 已分配新 UID，目标=源日历就是副本，先确认不要拒绝 `to == source`。

---

## 「复制到我的日历」改成「复制」

- **现象：** 文案像只能抄进「我的」默认日历。不能明确 A 复制到 B，也不能在同一本里做副本。复制完不打开新条。
- **位置：** locale `copy` / `copy.title`；`copyEvent(id, to)`；`confirmCopy` 只 Toast + `invalidateQueries`。默认目标是 `writableCalendars[0]`，不是侧栏当前勾选的第一本可写（快捷创建用的是 `firstVisibleWritableCalendarId`）。目标日历若没勾选，复制后格子上看不见。
- **思路：** 按钮和对话框标题改「复制」。源日历只读展示 + 目标可写下拉（**包含源自己**）。默认用 `firstVisibleWritableCalendarId`。成功后勾上目标日历、用新 `id` 打开编辑侧栏。无写权限的不要进列表。`to == source` 后端已发新 UID，不要拒绝。
