# 15 · 今日页好看一点

范围：**小**。本批 1 条。可与 [14](14-widget.md) **并行**（`OverviewView` vs `components/widget`）。

主要文件：`OverviewView.vue`、`components/overview/*`。

参考：日历 Agenda、待办今天视图。不要新设计系统。

不要顺手改：widget（14）、待办排序（13）。

## 怎么修

不必拆子代理。和 14 同时开的话约定：只改 `frontend/src/views/app/OverviewView.vue` 与 `frontend/src/components/overview/**`。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。

---

## 进入页（今日）对齐列表 / 今天视图

- **现象：** `/app` 今日概览块和日历列表、待办今天不是同一套行。
- **位置：** `OverviewPanel` / 近期待办 / 日程列表。
- **思路：** 行结构抄 `TaskRow` 和日历 agenda：时间、标题、标签、日历色。不要大卡片、不要插画。空态用现有 `EmptyState`。
