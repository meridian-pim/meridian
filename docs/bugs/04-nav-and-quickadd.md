# 04 · 导航文案和多余新建框

范围：**小**。本批 3 条，互不抢文件。

主要文件：`CalendarCollectionNav.vue`、`nav.ts`、`zh-CN.ts`、`en-US.ts`、`TasksView.vue`、`TaskQuickAdd.vue`、`TimerBar.vue`、`TimeView.vue`。

不要顺手改：集合右键（[10](10-collection-context.md)）、通讯录管理页（[11](11-addressbook-manage.md)）、计时计划列（[16](16-time-page.md)）。

## 怎么修

**三路并行**（`cursor-grok-4.6-xhigh-fast`）：

1. 去掉「我的日历」下面的日历管理链接；测 `calendarCollectionNav.spec.ts`
2. `app.nav.tags` 改成「标签管理」；中英 locale + `shell.spec.ts`
3. 待办页拆掉顶上 `TaskQuickAdd`；计时页拆掉 `TimerBar` 里「描述 + 开始」那一行。进行中计时列表留下。顶栏 `CreateMenu` 已有新建任务 / 开始计时

---

## 「日历管理」出现两次

- **现象：** 「我的日历」列表底是「管理日历」，脚部导航是「日历管理」。两处进同一页。
- **位置：** `CalendarCollectionNav` 最后一项（`app.calendar.manage.link`）；`APP_FOOTER_NAV` 的 `app-calendars`（`app.nav.calendars`）。
- **思路：** 列表里那条删掉，只留脚部「日历管理」。`calendarCollectionNav.spec.ts` 里找 `/app/calendars` 的断言改到壳层脚部。

## 「标签」改成「标签管理」

- **现象：** 脚部是「标签」，和「日历管理」不齐。
- **位置：** `app.nav.tags`（脚部「标签」）。已有 `app.tags.manage` =「管理标签」，`TagsView` 没用。
- **思路：** 脚部和页标题都改成「标签管理」，和「日历管理」齐。能复用 `app.tags.manage` 就复用，不要第三套文案。

## 待办页、计时页顶上的新建框删掉

- **现象：** 顶栏已经能新建待办 / 开始计时，页内又有一条输入框。
- **位置：** `TasksView` 的 `TaskQuickAdd`；`TimerBar` 的 `Input` + 开始按钮。
- **思路：** 待办页去掉 QuickAdd。计时去掉「描述 + 开始」表单，**进行中的秒表行留下**。开始计时只走顶栏 / 命令面板。`TaskQuickAdd` 文件可以先留着，没引用再删。
