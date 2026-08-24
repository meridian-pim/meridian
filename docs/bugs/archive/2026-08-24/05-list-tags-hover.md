# 05 · 待办列表：芯片、选中描边、悬停浮窗

状态：已完成

范围：**中**（同一 `TaskRow`）。本批 3 条。日历 agenda 没有独立行，芯片已在 [03](03-calendar-event-bar.md) 的 `CalendarEventBar` 做完。

主要文件：`frontend/src/components/tasks/TaskRow.vue`、`frontend/src/components/tasks/__tests__/taskRow.spec.ts`。

不要顺手改：`CalendarEventBar.vue`（[03](03-calendar-event-bar.md)）；网格 selected（[04](04-draft-and-selection.md)）；`ContextMenuItem` 删除色（[01](01-task-context-delete.md) 应已修）；`widget/TaskRow.vue`；`ItemContextMenu.vue` 菜单项。

## 怎么修

**须等 03** 的芯片样式（`Badge` + 灰描边 + 圆点降级）定稿再抄到行上，避免两套 pill。同文件，**不必拆子代理**。可与 [04](04-draft-and-selection.md)、[06](06-contacts-row.md) 同一轮（不同 vue）。

子代理 `model`：**`cursor-grok-4.6-xhigh`**。

修完跑：`taskRow.spec.ts`。子代理不要 commit。

---

## 列表项目标签以日历条相同样式显示在标题之后

- **现象：** `TaskRow` 标题后最多 2 个 `#name` 纯文字（有色则着色，没色 muted）。不是芯片，没灰轮廓，挤不下也不会收成圆点。日历 `listWeek` 与网格共用 `CalendarEventBar`，不在本批。
- **位置：** `TaskRow.vue` 的 `rowTags`（`slice(0, 2)` + `colorFor`）。对照：[03](03-calendar-event-bar.md) 定稿的 Badge 芯片。
- **思路：** 改标题后的 `rowTags` 循环，复用 03 同一套 `Badge` / `tagBadgeStyle` / 无色 outline。挤不下用同一套圆点，不要新组件。不要改详情页 Badge。

## 待办列表选中查看详情或编辑时加描边

- **现象：** 选中只有 `bg-surface-sunken` + `aria-current="true"`，没有 ring/border。逾期左 `border-l-warning` 与选中无关。
- **位置：** `TaskRow.vue`：`selected && 'bg-surface-sunken'`；`TasksView` 把 `:selected-key="selectedOccurrence ? occurrenceRowKey(selectedOccurrence) : null"` 传给列表。
- **思路：** 在现有底色上加 inset ring（约 2px brand，对齐网格 [04](04-draft-and-selection.md) 的描边 token）。保留 `aria-current`。不要整行涂实心 brand。不要新建选中 store。

## 待办列表悬停浮窗信息增加并美化

- **现象：** 待办行没有 Tooltip/HoverCard，只有标题 `title` 截断。行上可见标题、最多 2 标签、铃铛、优先级、到期。`TaskOccurrenceOut` 没有 `description`，悬停不要默默加详情请求。
- **位置：** `TaskRow.vue`；现成 `Tooltip`（日历条已用）或未使用的 `HoverCard`。
- **思路：** 包现成 `Tooltip`（或 `HoverCard`）。内容用已有字段：标题、到期、日历名、标签、优先级/状态；过长 `line-clamp`。排版对齐 03 美化后的浮窗，不要新浮窗组件。嵌套在 `ItemContextMenu` **内部**，不要改共享菜单组件。
