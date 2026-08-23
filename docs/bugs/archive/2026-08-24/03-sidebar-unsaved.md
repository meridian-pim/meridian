# 03 · 单侧栏、出入动画、未保存三选一

范围：**大**（所有编辑/详情共用一块侧栏）。本批 3 条。后面复制后开编辑、集合详情、计时侧栏都靠这里。

主要文件：`ResponsiveDetailPanel.vue`、`useUnsavedGuard.ts`（没有就新建这一份）、`CalendarView.vue`、`TasksView.vue`、`ContactsView.vue`、`TimeView.vue`（本批只接线，计时改侧栏是 [16](16-time-page.md)）。

不要顺手改：计时计划/实际合并（[16](16-time-page.md)）、集合右键详情（[10](10-collection-context.md)）。

## 怎么修

**先串行做面板，再并行接线。**

1. 主会话或一个子代理：`ResponsiveDetailPanel` 互斥 API + 出入动画。
2. 一个子代理：抽出 `useUnsavedGuard`（保存 / 放弃 / 取消；放弃两步确认；`beforeunload`）。
3. 面板和守卫落地后，日历 / 待办 / 联系人三个 View **可并行**（各改各的文件，上限 3）。`TimeView` 本批只预留 `maybeClose`，不要把 Dialog 改成侧栏。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。不要同时改 `ResponsiveDetailPanel` 和三个 View。

---

## 编辑、详情、其它编辑框互斥；点关闭关整栏

- **现象：** 侧栏按设计只有一块。打开编辑应关掉详情，打开详情应关掉编辑；点关闭应整栏消失，不要留下空壳或底下另一层。
- **位置：** 日历已是 `editorOpen || detailOpen` 一个 `ResponsiveDetailPanel`。待办/联系人各有自己的开闭。历史是 `HistoryDrawer`，复制是 Dialog，计时是 `TimeRecordEditor` Dialog。
- **思路：** 每个 `/app` 页只挂一个 `ResponsiveDetailPanel`。同一时刻一种内容：详情 | 编辑 | 历史。开新的之前走未保存守卫。关闭按钮、Esc、点遮罩都 `open=false`，清掉 id / mode。不要再叠第二块侧栏。复制选日历仍可用短 Dialog（[07](07-copy-event.md)），选完开的编辑占这块侧栏。

## 侧栏出入动画

- **现象：** `v-if="open"` 瞬间出现/卸掉。
- **位置：** `ResponsiveDetailPanel` 的 `aside`。
- **思路：** 简单横向滑入/滑出 + 遮罩淡入，用已有 `--ease-enter` / 时长（§8）。`prefers-reduced-motion` 关掉位移。不要弹簧、不要改分屏门槛 1200。分屏（`split`）可以只做宽度过渡。

## 未保存：保存 / 放弃 / 取消；放弃两步；关标签也问

- **现象：** 脏草稿在很多路径会丢。放弃只有一步。关浏览器标签不问。
- **位置：** 待办换条走 `maybeClose`；日历点另一条只改 `detailOcc`，编辑器仍挂旧资源；联系人换条会 **watch 盖掉草稿**；日历 `openCreate` / `?new=1` 直接重置；待办 `c` 开新建也不问。`frontend/src` **没有** `beforeunload`。路由离开只有设置页 `SettingsProfileForm.onBeforeRouteLeave`。现有 `confirm()` 是一步「放弃」。
- **思路：** 一个守卫：脏且要离开 → 三按钮「保存 / 放弃 / 取消」。放弃再确认一次。保存成功再继续原动作。钩子必须覆盖：关侧栏 / Esc / 遮罩、换一条、开新建、切 Tab / 路由离开、`beforeunload`。联系人换条先问再加载。干净则不问。只读详情不提示。
