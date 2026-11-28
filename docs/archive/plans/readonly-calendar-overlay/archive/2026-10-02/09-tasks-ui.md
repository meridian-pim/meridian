# 09 · 待办 UI：覆盖完成与编辑

状态：已完成

范围：**中**（列表/面板与日历勾选对齐；文件与 08 基本不重叠）。本批 2 条。

主要文件：`frontend/src/views/app/TasksView.vue`、`frontend/src/components/tasks/TaskRow.vue`、`TaskGroup.vue`、`TaskEditPanel.vue`、`TaskEditForm.vue`、`complete.ts`、`frontend/src/api/tasks.ts`、`frontend/src/locales/*/tasks.ts`、`frontend/src/components/widget/TaskRow.vue`、`frontend/src/views/widget/TodayView.vue`。

不要顺手改：[08](08-calendar-ui.md) 的 `CalendarView.vue`（若 08 已接 `onTaskToggle` overlay，本批只对齐列表）、`isReadonlyCollection`、copy（待办本来没有 copy API）、`overlayConstrains` 侧栏过滤命名。

## 怎么做

**08 与 09 可同一轮**（不同 Vue 文件）。本批内部：先勾选完成，再面板编辑；`TaskRow.vue` 不要两路同时改。

1. （须串行）只读行重新画出 Checkbox；`completeTask` / 取消完成走 04 的 overlay complete；乐观更新抄 `applyCompleteOptimistic`。Widget 会话模式同样；`wdg_` / `interactive=0` 仍不能写。
2. （须串行，等第 1 步）`TaskEditPanel` / `TaskEditForm`：只读集合可编辑字段并保存 overlay；删除=隐藏；清除覆盖。重复范围继续 `askRecurrenceScope`。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要为了让表单可点就改 `CollectionPicker mode="write"` 全局规则。

做完跑：`complete.spec.ts`、`taskRow.spec.ts`、widget `TaskRow.spec.ts`：只读待办能勾选；请求打 complete 且集合仍是 external/generated；token 模式无勾选。子代理不要 commit。

---

## 只读待办勾选完成

- **目标：** 作业/学校待办可以在列表、日历（若 08 未做则本批补 `CalendarView.onTaskToggle`）、会话 Widget 上勾完成，只写覆盖层。
- **位置：** `TasksView.readonlyIds` 今天用来 **不渲染** Checkbox；改为仍只读集合、但允许 overlay 勾选。`TaskRow.readonly` 语义拆成「源只读」vs「禁止勾选」。
- **思路：**
  - 源只读视觉（锁、虚线条）保留；不要假装这是 local 日历。
  - `completeMutation` 换同一 URL，后端 04 已分叉；前端主要是拿掉 early return。
  - Widget：`TodayView.writable` 是看板级；还要按条目 collection 允许 overlay 勾选。token 模式继续静态。

---

## 只读待办编辑面板

- **目标：** 打开只读待办可以改标题/日期/完成态并保存覆盖层，可以隐藏，可以清除覆盖。
- **位置：** `TaskEditPanel.taskWritable`、`TaskEditForm.canEdit`（今天半透明 + `pointer-events-none`）。
- **思路：** 可编辑时走 `patchTask`（04 会写 overlay）。日历选择锁在源集合。不要用 `STATUS:CANCELLED` 冒充 hide。隐藏行在列表里浅色仍在，与日历 08 一致。
