# 03 · 右键失踪 / 贴边溢出 / 悬浮信息

状态：已完成

范围：**中**（同一交互壳三条：触发嵌套、Teleport 定位、Tooltip 内容）。本批 3 条。GitLab **#27** + 澄清。

主要文件：`frontend/src/components/common/ItemContextMenu.vue`、`TaskRow.vue`、`ContactsList.vue`、`CalendarCollectionNav.vue`、`AddressbookCollectionNav.vue`、`CalendarView.vue`、`TimeView.vue`、`CalendarEventBar.vue`、可选 `ContextMenuContent.vue`。

不要顺手改：[01](01-task-due-vs-start.md) 的 due 计算（`TaskRow` 日期文案已在 01）；[02](02-admin-row-actions.md) DataTable ⋯；全局 `TooltipContent.vue` 默认主题；详情页 `EventDetails`/`ContactDetail`。

## 怎么修

**须串行，不要假并行。** A 与 B 抢 `ItemContextMenu.vue`；A 与 C 抢 `TaskRow.vue` / `ContactsList.vue`。

1. **（须串行 · 先 A）** 右键失踪：保证 `ContextMenuTrigger` 落到单一可交互 DOM。调换 Tooltip / ContextMenu 嵌套，或去掉 Trigger `as-child` 改包一层。侧栏 Trigger 包 `label`，tooltip 另挂。完成前不要开 B/C。
2. **（须串行 · A 完成后再 B）** 贴边：Teleport 分支按视口 clamp `clientX/Y`（日历/工时无 default slot 的菜单）。列表 Reka `ContextMenuContent` 可加 `collisionPadding`。不要第二套菜单。
3. **（须串行 · A 完成后再 C；可与 B 并行仅当不改 `ItemContextMenu`）** 悬浮：标题加粗；其余行「字段名 + 值」（复用现有 i18n）；弹出跟鼠标、移开隐藏。不要改全局 Tooltip 默认色。C 与 B 文件基本不重叠，**B 与 C 可并行**（B：`ItemContextMenu` + CalendarView/TimeView；C：`CalendarEventBar` + 行内 Tooltip 段落）。A 未完成时禁止并行 C。
4. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。创建并行后必须等齐。

修完跑：相关 `*Nav.spec`、`calendarEventBar`、`taskRow`；手工验待办/联系人/日历列表右键、网格边缘右键、悬浮。子代理不要 commit。

---

## 事件、联系人和日历列表右键失踪，出现浏览器菜单

- **现象：** 右键不出应用菜单，只出浏览器默认菜单。`TaskRow` / `ContactsList` 把 `Tooltip` 当 `ItemContextMenu` 默认插槽根；Trigger `as-child` 落到 `TooltipRoot`（无实节点）则 preventDefault 挂不上。侧栏日历/通讯录多层 as-child + tooltip 也可能断。网格事件走 `CalendarEngine` `preventDefault`，按代码不应出原生菜单（网格溢出是下一条）。
- **位置：** `ItemContextMenu.vue`；`TaskRow.vue`；`ContactsList.vue`；`CalendarCollectionNav.vue`；`AddressbookCollectionNav.vue`。对照：`TimeRecordBlock.vue` 有 `@contextmenu.prevent`。
- **思路：** Trigger 直接包可交互 DOM。复用现成 `ItemContextMenu`，不要新建菜单组件。

---

## 靠边缘右键（含日历事件）菜单超出画面

- **现象：** 靠近视口边缘打开时菜单被裁切/跑出屏幕。日历与工时用 Teleport：`left/top = clientX/Y`，无 clamp。列表 Reka ContextMenu 一般会避让，但包装层未传 `collisionPadding`。
- **位置：** `ItemContextMenu.vue` Teleport；`CalendarView.vue` `onEventContextMenu` + `contextPos`；`TimeView.vue` 同模式；可选 `ContextMenuContent.vue`。
- **思路：** Teleport 打开前按菜单尺寸与视口 clamp。列表侧加 collisionPadding。不要为贴边再写一套菜单。

---

## 列表/日历悬浮信息简陋

- **现象：** 已有 Tooltip，多行为裸值（无字段名）；标题最多 `font-medium`；锚定触发元素而非鼠标。移开隐藏已是默认。用户要：更多信息、跟鼠标、移开隐藏、标题加粗、除标题外每行字段名。
- **位置：** `CalendarEventBar.vue` TooltipContent；`TaskRow.vue`、`ContactsList.vue` 同类 Tooltip。`HoverCard` 已装未用。i18n 如 `locales/zh-CN/calendar.ts` 可复用。
- **思路：** 行内排版 + 指针旁定位。须服从本批第一条修完后的 Trigger 结构。不要改全局 `TooltipContent` 默认色，不要动详情页。
