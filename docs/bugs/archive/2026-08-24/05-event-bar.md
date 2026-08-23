# 05 · 日程条：完成色、进行中、信息、标签竖条、悬停

范围：**小**（同一套渲染）。本批 5 条。

主要文件：`CalendarEventBar.vue`、`fullcalendar-theme.css`、`CalendarEngine.vue`（`eventClassNames` / `extendedProps`）、`occurrence.ts`。

不要顺手改：拖拽边缘时间（[06](06-drag-undo-times.md)）、日历画待办（[09](09-calendar-tasks.md)）。

## 怎么修

同文件，**不必拆子代理**。主会话一次改 `CalendarEventBar` + 主题 CSS。

---

## 已完成颜色太淡

- **现象：** 过完/完成的条太透，深浅主题都一样淡。
- **位置：** `.meridian-event-past` `opacity: 0.7`；取消是 `0.5`。没有 completed class。
- **思路：** 已结束和 `STATUS=COMPLETED` / 待办 100% 用同一档，大约 `0.85`，**不要按主题再分两套**。取消仍 0.5 + 删除线。不要把背景透明度从 12% 再往下降。

## 进行中要看得出

- **现象：** 正在发生的事件和还没开始的长得一样。
- **位置：** 引擎没有「现在落在 start–end 内」的 class。Widget 已有 `current_event_ids`。
- **思路：** `now ∈ [start, end)` 加 `.meridian-event-live`。小细节即可：左色条加细脉冲或标题旁一个 `size-1.5` 的 brand 点。遵守「静」——不要整条闪、不要扫光。全天「今天」不要算进行中。

## 空间够时写下时间和标签

- **现象：** 周/日条够高时只显示标题（时间有时有 `timeText`）。
- **位置：** `CalendarEventBar`：`showTime` 仅非全天且非 short。标签只进 `aria-label`。
- **思路：** 高度够（非 `isShort`、周/日）显示时间 + 最多两个标签色点或短名。月视图 20px 仍只标题。全天不写钟点，标签有空间再写。

## 右侧竖条改成标签色，没有带色标签就藏

- **现象：** 左边是日历色条；标签色现在是紧贴左边的 `w-0.5` 细条，不像用户要的「右侧几条」。
- **位置：** `CalendarEventBar`：左 `meridian-event-bar` + 紧贴的 `w-0.5` 标签条。`visibleTagColors`（`lib/tags.ts`）**最多 2 条**。
- **思路：** 左条仍是日历色（§9.3，3px）。**右侧**画标签色竖条：有几个带颜色的标签就几条，去掉 2 条上限。比 `w-0.5` 粗一点（约 3px）。没有带色标签则整组不渲染。只读斜纹仍只打在左边日历条上。

## 鼠标悬停显示基础信息

- **现象：** 没有可读的日程摘要。
- **位置：** 只有 `aria-label`。
- **思路：** 已有 `Tooltip`。内容：标题、时间（或全天）、日历名、标签、状态。触屏不依赖悬停才能点开。
