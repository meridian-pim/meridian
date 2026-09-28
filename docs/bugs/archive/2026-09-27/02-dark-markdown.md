# 02 · 深色模式富文本黑字

状态：已完成

范围：**中**（同一对封装：chrome 主题 vs 内容主题 + CSS 被 `index.css` 盖掉）。本批 1 条。GitLab **#29**。

主要文件：`frontend/src/lib/markdown/options.ts`、`frontend/src/components/form/MarkdownEditor.vue`、`frontend/src/components/common/MarkdownBody.vue`、`frontend/src/styles/vditor-theme.css`、可选 `frontend/src/lib/markdown/loadVditor.ts`（仅当调整 CSS 引入顺序）、`MarkdownEditor.spec.ts` / `MarkdownBody.spec.ts`。

不要顺手改：[01](01-unsaved-discard.md) 的 `ConfirmDialog` / `useUnsavedGuard` / 各 Edit 面板壳；三个表单字段布局、`SmartTextInput` / `LinkedText`、工具栏/上传/mention/sanitize；`stores/ui.ts`、`main.css` token；不要 fork 一份 `content-theme/dark.css` 进仓库。

## 怎么修

**同 markdown 封装，不必拆。** 主会话一次做完。不要并行改 `options.ts` 和两个 Vue 文件。

1. **（须串行 · 主会话）** `vditorPreviewOptions`：把 `'dark'|'light'` 写到 `theme: { current }`（可带已有 `cdn` 推出来的 `path`），不要再塞进 `mode`（`mode` 是 mermaid/图表配色，本仓库已关图表）。`vditorEditorOptions` 除 chrome `theme: classic|dark` 外，设 `preview.theme.current`。
2. **（须串行 · 同上）** `MarkdownEditor`：`setTheme` 传两个参数（chrome + contentTheme）；`EditorHandle` 类型对齐 Vditor 4 的 `setTheme(theme, contentTheme?, …)`。继续用现有 `documentElement.dark` + `useMutationObserver`，不要新 composable。
3. **（须串行 · 同上）** `vditor-theme.css`：按 FullCalendar 先例加 **`.dark .vditor-reset`**（必要时 blockquote / kbd / 表格）→ `var(--color-content)` 等 token，特异性压过后加载的 `vditor/dist/index.css`（硬编码 `#24292e`）。不要新 `--vditor-*` 变量族。可选：把这份 CSS 改到 `loadVditor.ts` 里跟在 `index.css` 后面 import。
4. **（不必拆）** 单测断言 options / `setTheme` 第二参；现测完全不碰主题。
5. 子代理若用：`model`：**`cursor-grok-4.6-xhigh`**。不要同时改三个详情/三个表单（它们只挂这对封装）。

修完跑：`pnpm test -- MarkdownEditor MarkdownBody`（或 `options`）。手工：`.dark` 下打开事件/待办/联系人详情查看 + 编辑 wysiwyg，正文应是 `--color-content`，不是近黑字。子代理不要 commit。

---

## 深色模式下详情富文本和编辑器字体都是黑色看不清

- **现象：** 深色下详情**查看**和**编辑**正文都是近黑字（`#24292e`）压在 `surface` / `surface-sunken` 上。事件描述、待办描述、联系人备注是同一根因（都挂 `MarkdownEditor` / `MarkdownBody`）。查看根节点是 `.vditor-reset`，`html.dark` 不会给它加 `vditor--dark`。编辑默认 wysiwyg 工具栏能跟 `html.dark`（根上有 `vditor--dark`），正文在 `pre.vditor-reset` 上不吃 `--textarea-text-color`。源码区 `.vditor-sv` 往往可读；右侧预览若开着又回到黑字。
- **位置：** Vditor 两套 theme：chrome 是 `IOptions.theme` → `vditor--dark`；内容是 `preview.theme.current` → 全局 `<link id="vditorContentTheme">`。`vditorPreviewOptions` 把 `'dark'` 写进 `mode`；`MarkdownEditor.setTheme` 只传 chrome、不传 contentTheme；`vditor-theme.css` 的 `.vditor-reset { color: var(--color-content) }` 与 `index.css` 同选择器但更早加载，被 `#24292e` 盖掉。契约：`docs/plan/rich-text-details/02-vditor-wrapper.md`、`docs/adr/0015-markdown-details.md`、`docs/11-ui-design.md` §4.1 / §9.2。
- **思路：** 在现有封装上把 chrome dark 和内容 dark 都接到 `html.dark`，用更高特异性把正文色绑回 `--color-content`。不要新建主题体系，不要三条业务线各改一次。不要只靠 Vditor 自带 `dark.css`（GitHub 硬编码，且 `#vditorContentTheme` 全页一份）。
