# 11 · 日历快捷创建与提交

范围：**小**（日历页内聚）。本批 8 条。

主要文件：`EventQuickAdd.vue`、`CalendarView.vue`、`EventEditor.vue`、`EventEditorFields.vue`、`eventTimePresets.ts`。

不要顺手改：全天多一天（[05](05-calendar-allday-reminder.md)）、时区换算（[10](10-calendar-draft-timezone.md)）。

---

## 快捷创建不显示已选时段，常用时段还会改掉日期

- **现象：** 拖了下周五 14:00–16:00，层里看不到这段时间。点「今天 09:00」，保存的是今天，格子高亮还在周五。
- **位置：** 快捷层不渲染 `quickRange`。`applyQuickTimePreset` 用 `eventTimePresetValue(preset, new Date(), tz)` 覆盖 start/end。
- **思路：** 层里展示已选日期时间。预设应改**当前选区那一天**的钟点（「09:00 / 14:00」），「今天 / 明天」仅当选区就是今天时才合理；否则标签改成「上午 / 下午」或按选区日期格式化。改 `quickRange` 后同步 FullCalendar 选区。

## 完整编辑器里「常用时段」同样无视当前开始日

- **现象：** 下周四的事件点「今天 09:00」跳到今天。
- **位置：** `EventEditorFields.applyTimePreset` 同样 `new Date()`。
- **思路：** 与快捷层共用 `eventTimePresetValue`，锚点用 `form.start` 的日期，不是系统今天。

## 快捷保存标题为空时按钮仍可点，然后什么都不发生

- **现象：** 没填标题点保存，无校验、无 Toast。
- **位置：** `saveQuick` 里 `if (!summary) return`；`:disabled` 只绑 `submitting`。
- **思路：** 标题空则禁用保存，或回车/点击时把焦点拉回标题并显示字段错误。不要静默 return。

## 快捷创建总是写进第一个可写日历

- **现象：** 多日历时不知道进了哪本，层里没有选择。
- **位置：** `writableCalendars[0]`。
- **思路：** 快捷层显示当前日历名，可切换（短 Select）。默认用侧栏当前勾选里的第一个可写，而不是列表顺序第一个。

## 新建没有 loading，连点可能建两条

- **现象：** 完整编辑器保存不禁用、无 Spinner。冲突时可能叠两条 Toast。
- **位置：** `EventEditor` 保存按钮；`createMutation.onError` 与 `handleConflict` 都会 toast。
- **思路：** §7.6：提交中按钮禁用 + Spinner。`submitting` 时忽略第二次提交。412 只走 `handleConflict`，mutation `onError` 跳过已处理的冲突。

## `c` 打开的新建永远是当天 09:00–10:00

- **现象：** 下午三点按 `c`，表单仍是 09:00–10:00。
- **位置：** `defaultCreateTimes`：`${day}T09:00`。
- **思路：** 锚点日仍用当前 `date`（正在看的那天）。时刻取「现在往后取整到 30 分钟」起一小时；若已过当天则仍用 09:00 或次日，选定一种并在表单里看得见。顶栏新建不要改掉锚点日（[02](02-create-menu-url.md)）。

## 「更多选项」在有重复/标签时收不起来

- **现象：** 重复事件的完整表单永远展开。点「更多选项」想收，get 仍为 true。
- **位置：** `moreOpen` get：`expanded || hasAdvancedValues`，后者含 `form.rrule`。
- **思路：** §10.1「有值的分区默认展开」只在**打开时**初始化一次，之后尊重用户点收起。不要用 getter 把用户操作盖掉。

## 没有可写日历时点格子完全没反馈

- **现象：** 只有订阅日历时点空白无反应；按 `c` 才会提示。
- **位置：** `selectable` 为 false 时 `onSelect` 不触发。
- **思路：** 仍允许选区，松手 Toast「没有可写入的日历」。或日历网格上常驻只读说明。不要像坏掉。
