# 04 · 创建事件 / 待办日历交互

状态：已完成

范围：**大**（创建路径与编辑器联动）。本批 4 条。

主要文件：`frontend/src/views/app/CalendarView.vue`、`frontend/src/components/calendar/CalendarEngine.vue`、`EventEditor.vue` / `EventEditorFields.vue`、`eventTime.ts`、待办创建入口（`TaskEditPanel` / 日历上建待办的现有路径）、新建短菜单组件（建议 `components/calendar/` 下小文件）、相关单测与 e2e `calendar.spec.ts`（若已有拖选用例则扩，不强行新开整套 e2e）。

不要顺手改：[01](01-task-list-contrast-default.md)–[03](03-overview-home-settings.md)；不要重写 FullCalendar 封装；不要改 overlay 只读规则。

## 怎么做

**先解锁拖选时间联动，再新建选区与类型菜单；全天保留可并行小修。**

1. （须串行）拖选创建：去掉（或可解除）`lockTimes`；编辑器改起止时调用 `engine.selectRange` / 等价更新选区；日历上拖改选区回写表单。完成前不要开「点新建选区」以免两套草稿状态打架。
2. （须串行，等 1）点新建 / `?new=1`：若日历引擎已挂载，按默认时间 `selectRange`，并允许拖改；与拖选共用同一套「待建选区 ↔ 表单」状态。
3. （须串行，等 1）拖选结束：短菜单「事件 | 待办」→ 开对应编辑器并带上时间；待办创建走现有任务面板/表单，时间字段接同一选区。不要两路同时改 `CalendarView.vue`。
4. （可与 2/3 并行若只动表单辅助函数）切全天保留日期：核对 `eventFormTimesForAllDay` 在事件与待办表单的绑定；修 input `type` 切换丢值的路径。文件：`eventTime.ts`、`EventEditorFields.vue`、`TaskEditForm.vue`。
5. 子代理不指定 `model`。有在跑的子代理则先等待。

做完跑：`eventEditor*` / `eventTime` / `calendarView` 单测；手动：拖选改时间、点新建出选区、拖选选待办、切全天日期还在。子代理不要 commit。

---

## 拖选后可改时间且日历实时更新

- [x] **目标：** 拖选打开创建编辑器后，起止可编辑（不再只有 `locked-time-label`）；改表单 → 日历选区/预览条跟着变；在日历上拖选区 → 表单时间跟着变。
- **位置：** `CalendarView.onSelect` → `openCreate(..., lockTimes=true)`；`EventEditorFields` 的 `lockTimes` 分支；`CalendarEngine.selectRange` / `unselect`。
- **思路：** 拖选创建改为不锁时间，或锁仅作初始值仍显示输入。复用 `fcRangeToFormTimes` / `selectRange`，不要平行再搞一套 ghost event 数据源，除非选区 API 不够再用 FC event 草稿。

---

## 点新建时显示可拖待建选区

- [x] **目标：** 从工具栏/快捷键/URL 新建且日历视图已打开时，网格上出现与拖选同类的待建选区，可拖改时间；关闭编辑器则 `unselect`。
- **位置：** `openCreate` / `defaultCreateTimes` / `snappedCreateTimes`；`CalendarView` 在 `editorOpen && mode===create` 时同步选区。
- **思路：** 与上条共用同步逻辑。日历未挂载（窄屏只开表单）则退化为现状只开编辑器，不报错。

---

## 拖选后选择创建事件或待办

- [x] **目标：** 拖选结束先出短菜单（事件 / 待办）；选事件 → 现有事件编辑器；选待办 → 待办创建并带上该时间（全天/定时与选区一致）。取消菜单则 `unselect`、不建草稿。
- **位置：** `CalendarView.onSelect`；新建小菜单组件（Popover / Context 式均可，跟现有 shell 组件一致）；待办创建接 `TaskEditPanel` 或现有 `createOpen` 路径。
- **思路：** 不要在事件编辑器里塞「变成待办」作为本批主路径（决策已定为短菜单）。待办写入仍走 tasks API；只读日历集合不可写时沿用现有 toast。

---

## 切换全天保留日期部分

- [x] **目标：** 编辑事件或待办时切换「全天」，日期部分保留；只增删时间部分；用户不必重填日期。
- **位置：** `eventFormTimesForAllDay`（已有单测）；`EventEditorFields.onAllDayChange`、`TaskEditForm.onAllDayChange`；注意 `input type` 在 `date` ↔ `datetime-local` 切换时绑定值是否被浏览器清空。
- **思路：** 优先修绑定/转换调用，不新造第二套转换。补单测覆盖「有日期的 timed ↔ allDay」。若仅某一种表单有 bug，只改那条路径。
