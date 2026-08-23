# 06 · 拖拽：边缘时间、调整后撤回

范围：**中**。本批 2 条。

主要文件：`CalendarEngine.vue`、`CalendarView.vue`（`applyTimeChange`）、`CalendarEventBar.vue`（mirror）、`useToast.ts`。

不要顺手改：日程条静态样子（[05](05-event-bar.md) 先做完再动引擎）。

## 怎么修

同批文件和 05 有重叠，**05 完成后再做**。不必拆子代理。

---

## 拖时长/移动时在块的两端显示开始和结束

- **现象：** 抓边缘改时间时看不到将要落到几点，只能松手后看 Toast。
- **位置：** `displayEventEnd: false`，`timeText` 只有开始。镜像条复用 `CalendarEventBar`，短块连开始也没有。没有边缘 overlay。
- **思路：** 拖或缩放时在条的顶/底（全天左右）叠两个 `tabular-nums`，用用户 `default_tzid`。可以只在 `isMirror` / `isDragging` 时开。全天显示日期。松手拿掉。不要另开跟着鼠标的窗。

## 「已调整」Toast 加撤回

- **现象：** 成功文案是「已更新时间」，5 秒 success toast，没有撤回。删除 `scope=all` 已经走 `toasts.undo`。
- **位置：** `CalendarView.applyTimeChange`。格子先被 FullCalendar 挪走，问重复范围之后才 PATCH；取消/失败 `revert()`。
- **思路：** PATCH 前记下旧 `start`/`end`/`allDay`，成功后 `toasts.undo` 再 PATCH 回去。重复事件撤回用同一 scope。只读不要进这条。
