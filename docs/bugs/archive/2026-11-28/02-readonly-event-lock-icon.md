# 02 · 只读日程锁图标位置

状态：已完成

范围：**小**（事件条模板里挪/藏一个 `Lock`）。本批 1 条。GitLab **#34**。

主要文件：`frontend/src/components/calendar/CalendarEventBar.vue`、`frontend/src/components/calendar/__tests__/calendarEventBar.spec.ts`。

不要顺手改：`CalendarEngine.vue` / `occurrence.ts` / `taskCalendar.ts` / `fullcalendar-theme.css` 斜纹与 overlay class；`EventDetails` / `CalendarCollectionNav` 的锁；`FollowCursorInfo`；[01](01-global-search-results.md) Command；[04](04-overlay-second-edit-500.md) 保存路径；不要顺手把 §9.5「悬停才出锁」做成 hover-only（未单独开 issue）。

## 怎么修

**同文件，不必拆。** 主会话一次做完。

1. **（不必拆 · 主会话）** 把 `Lock` 从 `flex-col` 底部图标行挪到标题行（与 `SquareCheck` / `Timer` 同级、标题前），或按产品取舍直接不渲染 `Lock`（左斜纹 `meridian-event-bar-readonly` 已表达只读）。复用现有 lucide `Lock` `size-3`。
2. **（不必拆）** `Bell` 可仍跟 meta 行或一并进标题行，但不要借机重做标签/时间多行布局、不要改 `eventMinHeight`。
3. **（不必拆）** `calendarEventBar.spec.ts` 补「只读时锁在标题前 / 或不存在」。
4. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改 Engine / occurrence。

修完跑：`pnpm test -- calendarEventBar`。手工：周/日非短条只读事件 → 锁在标题前或不可见，不再沉底。子代理不要 commit。

---

## 只读日程在日历视图上的小图标位置错误

- **现象：** 周/日非短条上，只读事件的 `Lock`（及同组 `Bell`）落在多行布局第 4 行（时间、标签之后），视觉在条最下方；月视图/短条因 `showIcons` 往往不画锁。左斜纹仍在。
- **位置：** `CalendarEventBar.vue` 的 `showIcons`、标题行（live / task / timer 已在标题前）、底部 `Bell`+`Lock` 行；`CalendarEngine` `#eventContent` 只透传 `readOnly`。归档 `archive/2026-08-24/03-calendar-event-bar.md` 曾把布局定为「1 标题 / 2 时间 / 3 标签 / 4 Bell·Lock」→ 锁沉底；`docs/11-ui-design.md` §9.5 写「悬停时标题右侧锁」+ 左斜纹——与用户现要求「标题之前或干脆不显示」不完全一致，本批按 issue 原文做。
- **思路：** 只改条上图标 DOM 顺序或是否渲染。不要动 `readOnly` 映射、斜纹 CSS、详情页锁。
