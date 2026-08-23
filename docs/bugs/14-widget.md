# 14 · Widget：列表样子、字号、重要日子、三点

范围：**中**。本批 5 条。排序走账号默认预设，见 [13](13-task-sort-presets.md)（13 没做完就先不要改 widget 排序）。

主要文件：`views/widget/TodayView.vue`、`components/widget/*`（`EventRow`、`TaskRow`、`DateRow`、`WidgetMenu`、`BoardColumn`）、`docs/12-widget-ui.md`（字号和隔离写死了，本批一起改）。

参考长相：**日历 Agenda / 列表视图**、**待办「今天」视图**（`TaskRow.vue`）。用户说先直接用上去——复制结构和 class，能不 import `/app` 就不 import。

不要顺手改：今日页 `/app` 概览（[15](15-overview.md)，文件不同，可并行）。

## 怎么修

**两路并行**（13 已完成后）：

1. 菜单对比度 + 重要日子改到日期旁图标 + 字号。文件：`WidgetMenu`、`TodayView` 头、`12-widget-ui.md` §3.2。
2. 行皮肤对齐列表/今天视图 + 容器查询排版。文件：`EventRow` / `TaskRow` / `BoardColumn`。

子代理 `model`：`cursor-grok-4.6-xhigh-fast`。不要同时改 `TodayView.vue`。

---

## UI 太简陋，先套列表和今天视图

- **现象：** 行是 `text-xs` 紧凑灰字，和 `/app` 待办行、日历 agenda 不像一套产品。
- **位置：** `EventRow` / `TaskRow` / `DateRow`。
- **思路：** 照 `TaskRow` 和日历 list 行抄：左色/状态、标题、时间、标签点。Widget 仍无外壳、无 FAB。契约：改 `12-widget-ui.md`「比 /app 小一档」——本轮用户要更大。

## 三点菜单太浅

- **现象：** `text-content-muted/40`，几乎隐形。
- **位置：** `WidgetMenu.vue` 的 `⋯`。
- **思路：** 至少 `text-content-muted`，hover 用 `content`。不要靠 40% 透明当「静」。

## 重要日子不要始终占一栏

- **现象：** 默认 `sections` 含 `dates`，一整列「重要日子」一直在。行上没有生日/纪念日图标。
- **位置：** `TodayView` 的 dates `BoardColumn`；`DateRow.vue` 只画标题 + 相对日期。API 已有 `generated_kind`（`birthday` / `anniversary` / `custom_date`，`widget.py` `load_generated_kinds`），前端类型也有，**没画出来**。
- **思路：** 默认去掉常驻日期栏。当天有重要日子时，在**日期文字后面**按 `generated_kind` 画小图标，可以多个。没有则什么都不画。`?sections=dates` 仍可强制打开旧栏。

## 时间、日期加大，其它字也略大

- **现象：** 契约写死 12px / 11px；时钟大屏才 `text-4xl`。
- **位置：** `12-widget-ui.md` §3.2；`TodayView` 头；各 Row `text-xs`。
- **思路：** 时钟和日期再升一档；行文从 12px 到约 14px。改契约，不要留着旧数字和代码两套。

## 自适应排版，好看一点

- **现象：** 已有 `@min-[480px]` / `@min-[900px]` 分列，小窗仍挤。
- **位置：** `TodayView` grid。
- **思路：** 继续容器查询，不要媒体查询视口。窄：时钟 + 下一件 + 一条列表。宽：现有多列。少分割线、少空 `BoardColumn` 标题墙。
