# 10 · 我的日历 / 待办列表右键

范围：**中**。本批 2 条。依赖 [03](03-sidebar-unsaved.md) 的单侧栏。

主要文件：`CalendarCollectionNav.vue`、`CalendarsView.vue`（改名/颜色已有）、新建 `CollectionDetail.vue`（或同等）、`AppLayout.vue`。

不要顺手改：脚部「日历管理」去重（[04](04-nav-and-quickadd.md) 应已删列表里的链接）、通讯录管理页（[11](11-addressbook-manage.md)）。

## 怎么修

一个子代理做右键菜单（改名、颜色，复用 `CalendarsView` 的 patch）。
另一个等菜单 API 稳定后做「查看详情」侧栏（日历 + 该集合待办）。

若两人会抢 `CalendarCollectionNav.vue`，**串行**：先菜单，再详情入口。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 我的日历右键：改名、颜色、详情

- **现象：** 侧栏日历项只能勾选显示。改名和颜色要进管理页。
- **位置：** `CalendarCollectionNav` 只有 Checkbox + 色点。`CalendarsView` 已有 rename / color / patch。
- **思路：** 项上 `ContextMenu`：重命名、改颜色、查看详情。只读/外部：详情可以，改名和颜色隐藏或禁用。改名、颜色调现有 `patchCalendar`，不要复制一套表单。

## 待办列表同样；详情是整本日历 + 待办

- **现象：** 待办页用的是同一份 `CalendarCollectionNav`（`AppLayout` 在 calendar/tasks/time 都挂）。没有「这本里的事件和待办」总览。
- **位置：** 同一组件。没有集合详情面板。
- **思路：** 不要第二份列表。同一右键。详情开 [03](03-sidebar-unsaved.md) 侧栏：集合名、颜色、来源、该集合近期事件 + 待办（两个短列表）。不要做成第二本日历管理。
