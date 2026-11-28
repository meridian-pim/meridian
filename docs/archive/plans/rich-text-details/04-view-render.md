# 04 · 三个详情查看渲染 Markdown

状态：已完成

范围：**中**（三个查看组件不重叠）。本批 3 条。

主要文件：`frontend/src/components/calendar/EventDetails.vue`、`frontend/src/components/tasks/TaskDetailSummary.vue`、`frontend/src/components/contacts/ContactDetail.vue`。

不要顺手改：[02](02-vditor-wrapper.md) 的 `MarkdownBody` 实现、[03](03-edit-fields.md) 的表单、标题行的 `LinkedText`、`CalendarEventBar` 悬停、`SearchResults` snippet、Widget、`HistoryDrawer`、联系人列表行的 `notesFirstLine`（仍取第一行纯文本 truncate）。

## 怎么做

**三路并行**（文件不重叠）。创建后必须等齐。子代理 `model`：**`cursor-grok-4.6-xhigh`**。

1. （可并行）`EventDetails.vue`：描述从 `LinkedText` 换成 `MarkdownBody`。
2. （可并行）`TaskDetailSummary.vue`：同上。
3. （可并行）`ContactDetail.vue`：备注同上。

标题/姓名继续 `LinkedText`（无 `multiline`）。不要改 `LinkedText.vue` 本身去「顺带支持 markdown」。

若与 [03](03-edit-fields.md) 同一轮：等 03 四路结束后再开这三路。

做完跑：各详情组件现有 spec（若无描述断言则补「渲染标题语法 / 转义 HTML / `@` 可点」）；相关 e2e 若有填描述则看一眼。子代理不要 commit。

---

## 事件详情查看渲染 Markdown

- **目标：** 打开事件详情时，描述按 GFM 渲染；合法 `@` 点进对应面板；恶意 HTML 不执行。
- **位置：** `EventDetails.vue` 里 sunken box 那块 `LinkedText`；仍先 `GET` `EventOut.description`（含 overlay 字段赢后的字符串）。
- **思路：** 换成 `MarkdownBody`。空描述仍不占那一块。只读锁、overlay 徽章、清除覆盖、复制按钮不动。日历条/Popover 不做描述预览。

---

## 待办详情查看渲染 Markdown

- **目标：** 待办只读摘要里的描述同样渲染。
- **位置：** `TaskDetailSummary.vue` 包着 `task.description` 的 `<p>` / `LinkedText`。
- **思路：** 换成 `MarkdownBody`。不要改列表 `TaskRow`（occurrence 没有 description）。

---

## 联系人备注查看渲染 Markdown

- **目标：** 联系人详情「备注」定义列表里渲染 Markdown，`@` 可跳转。
- **位置：** `ContactDetail.vue` 备注 `<dd>`。
- **思路：** 换成 `MarkdownBody`。列表/悬停仍用 `notesFirstLine` 纯文本，不在本批做卡片级渲染。
