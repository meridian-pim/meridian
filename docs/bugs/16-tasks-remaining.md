# 16 · 其余待办问题

范围：**小**。前序 [04](04-tasks-pagination-complete.md) / [12](12-tasks-edit-and-quickadd.md) 未覆盖的中低项。

主要文件：`grouping.ts`、`TaskFilters.vue`、`TaskRow.vue`、`TaskGroup.vue`、`ContentToolbar.vue`、`CollectionPicker.vue`、`RecurrenceScopeDialog.vue`。

---

## 重复待办列表日期用母件 `due`

- **现象：** 每周重复的每一期都显示同一个截止日期，或全部堆进逾期。
- **位置：** `occurrenceDueKey` 优先 `item.due` 而不是该次 `instance_start`。列表 `due` 来自资源投影。
- **思路：** 分组、行上日期、详情摘要都用**这一次**的到期（occurrence 的 `instance_start` / 实例 due）。母件 due 只在没有实例信息时回退。需要的话让 API 序列化实例日期，不要前端猜。这是正确性，优先于下面的样式项。

## 四个视图和「逾期」开关语义打架

- **现象：** 「将至」看不到逾期；「今天」再点「逾期」藏掉今天到期的；「已完成」+「逾期」永远空。
- **思路：** 「逾期」只在 today/all 有意义；completed/upcoming 隐藏该按钮。today 的逾期是默认的一部分（[04](04-tasks-pagination-complete.md)），开关改成「只看逾期」时不要把「今天到期未逾期」的定义搞反——文案写清。

## 顶栏视图 + 筛选窄屏挤成一条横滑

- **现象：** 两层 `overflow-x-auto` 抢手势。快速添加在手机上把列表顶矮，滚列表输入栏被卷走。
- **思路：** 视图 Tabs 单独一行；筛选进「筛选」Sheet。QuickAdd 在列表滚动容器外吸顶。

## 列表分组不吸顶、当前行无高亮、长标题截断无 title

- **思路：** 组头 `sticky`。选中行 `aria-current` + 背景。标题 `title` 或 hover 不截断。

## 逾期 / 优先级在行上几乎看不出来

- **思路：** 逾期行左侧条或背景 `warning`（§2 语义色）。优先级用色档或图标，不要三档都是 muted 小字。行上可显示一两个标签。铃铛补 aria-label。

## 宽屏打开详情列表突然变窄；完成在组间硬跳

- **思路：** 分屏过渡见 [08](08-responsive-detail-panel.md)。完成不要改 `key` 导致跨 `<ul>` 销毁；可先留在本组再移。切 tab 时不要用新 view 去套 `keepPreviousData` 的旧列表（换 view 清 placeholder）。

## 编辑里能选到不能放 VTODO 的日历

- **思路：** Picker 按 `supported_components` 过滤，与 QuickAdd 一致。只读说明见 [14](14-shell-layout-chrome.md)。

## 重复范围对话框：无 `recurrence_id` 时仍说「默认仅此次」

- **思路：** 禁用前两项时改说明：「这次没有实例 id，将改动全部」。默认值与文案一致。

## 412 冲突「你的修改」只保住标题/日期/描述

- **思路：** stash 标签、优先级、提醒、日历、重复。与日历冲突稿（[10](10-calendar-draft-timezone.md)）同一模式。
