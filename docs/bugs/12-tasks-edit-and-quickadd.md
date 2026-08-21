# 12 · 待办编辑与快速添加

范围：**中**（TasksView + QuickAdd + EditPanel，不碰 today API 窗口）。本批 8 条。

主要文件：`TaskQuickAdd.vue`、`quickAdd.ts`、`TasksView.vue`、`TaskEditPanel.vue`、`TaskEditForm.vue`、`TaskDetailSummary.vue`。

不要顺手改：today 分页假空（[04](04-tasks-pagination-complete.md)）、完成冻表（[07](07-refreshing-frame.md)）、分屏卸载（[08](08-responsive-detail-panel.md)）。

---

## 快速添加文案承诺「明天」和 `#标签」，标题里两者都不按承诺生效

- **现象：** 「买菜 明天」或未点选的 `#工作` 提交后标题原样带着，截止日期空、标签未写。
- **位置：** 占位符在 locale；`parseQuickAdd` 只 trim。§10.2a：**日期不是智能文本语法**，标题里的「明天」本来就不该解析。
- **思路：** 改占位符，不要教用户在标题里写「明天」。日期只用旁边的选择器 / 预设。`#` 只在选中补全后成为标签（已有行为），占位符写成「标题，输入 # 选标签」。不要在 parseQuickAdd 里做自然语言日期（与设计冲突，见 [18](18-by-design.md)）。

## 快速添加一提交就清空，失败找不回

- **现象：** 网络错误 Toast 出现时标题、日期、标签已经空了。
- **位置：** `emit('submit')` 之后立刻清空，不等 mutation 成功。
- **思路：** 成功回调再清空。失败保留草稿。提交中禁用输入可以留，但不要先擦。

## 快速添加不显示、也不能选日历

- **现象：** 多日历时静默写进第一个可写日历。
- **位置：** `defaultCalendarId = writableCalendars[0]`，模板无选择器。
- **思路：** 折叠「更多」或一行小字显示日历名并可切换。默认与当前筛选的日历一致。

## Esc、换一行、点摘要标签会丢掉未保存草稿

- **现象：** 改了标题按 Esc 面板关掉且不询问；点另一行草稿没了；点摘要 `#标签` 跳到 `view=all` 并清掉 `id`。只换标签内容、数量不变时也不算 dirty。
- **位置：** Esc 直接 `panelOpen = false`，不走 `maybeClose`。`isDirty()` 对 tags 只比 `length`。
- **思路：** 所有关闭路径（Esc、换行、路由标签链接、分屏关闭）走同一套 `maybeClose`。tags 比集合内容。摘要里的标签不要用会清 `id` 的 `RouterLink`，或 `@click.prevent` 只加筛选、保留当前任务。

## 详情面板没有「完成」；手机打开后列表被挡住

- **现象：** 窄屏看不到列表勾选框，面板里也没有完成。
- **位置：** 完成只在 `TaskRow` 的 Checkbox。
- **思路：** 面板顶栏加完成 / 取消完成，与列表勾选同一 mutation。抽屉不盖顶栏见 [08](08-responsive-detail-panel.md)。

## 编辑面板上半只读摘要和下半表单重复

- **现象：** 标题、日期、日历、标签、描述出现两次。状态显示 `NEEDS-ACTION`。摘要里的标签可点，和表单抢交互。
- **位置：** 面板始终同时挂 `TaskDetailSummary` 和 `TaskEditForm`。
- **思路：** 可写时只留表单（默认标题 + 截止日期，§10.1）。只读 / 外部日历才用摘要。状态用 i18n，不要协议枚举。

## 带时刻的到期日在编辑里变成纯日期，保存丢掉时刻

- **现象：** 摘要「8月21日 14:00」，下面只有 `2026-08-21`。改一天再保存变成全天。
- **位置：** `NaturalDateInput type="date"`；`buildTaskPatch` 在 dueChanged 时写 `time_type: 'date'`。
- **思路：** 原 `time_type` 是 datetime 就保留时刻（改日不改钟点），或提供可选时间。PATCH 不要无故把 `time_type` 打成 `date`。列表也可以显示时刻。

## 深链 `?id=&rid=` 找不到实例时范围变成「全部」

- **现象：** 打开了面板，但「仅此次 / 此次及以后」禁用，保存可能改整串。
- **位置：** `selectedOccurrence` 只从已加载 `items` 匹配。
- **思路：** URL 里的 `rid` 传给表单，即使当前页没有这条 occurrence。匹配失败要拉这一条资源 / 实例，不要静默 `occurrence === null`。范围文案与禁用原因一致（[16](16-tasks-remaining.md)）。
