# 02 · Vditor 封装

状态：已完成

范围：**大**（新 npm 包、静态资源、XSS、编辑/查看两个公共组件，后面三块 UI 都挂这里）。本批 2 条。

主要文件：`frontend/package.json`、`frontend/package-lock.json`、`frontend/vite.config.ts`、`frontend/src/components/form/MarkdownEditor.vue`、`frontend/src/components/common/MarkdownBody.vue`、`frontend/src/styles/`（Vditor 主题接到 `.dark` token）、`docs/11-ui-design.md`（§2 已在 01 写表行，本批不要改契约句）。

不要顺手改：[01](01-adr-and-contracts.md) 的 ADR 正文、[03](03-edit-fields.md) 的三个表单、[04](04-view-render.md) 的三个详情查看、`SmartTextInput.vue`、`LinkedText.vue`、`components/ui/**`、后端。

## 怎么做

**须串行：先依赖与自托管，再写两个 Vue 封装。** 不要两路同时改 `package.json`。

1. （须串行 / 主会话或一路子代理）加上 `vditor`、锁文件、Vite 把 `node_modules/vditor/dist` 打进自托管资源、关掉默认 CDN。完成前不要写业务表单。
2. （须串行，等第 1 步）实现 `MarkdownEditor` 与 `MarkdownBody` 及单测。动态 import，对标 `loadCalendarEngine()`。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `EventEditorFields.vue`。

做完跑：新封装的 Vitest；`frontend` 构建能过（确认没有请求 unpkg/jsdelivr）。子代理不要 commit。

---

## 自托管 Vditor，禁止运行时 CDN

- **目标：** `npm` 里有 `vditor`；生产/开发加载编辑器时**不**请求公网 CDN；主题跟 `.dark`。
- **位置：** `frontend/package.json`、`package-lock.json`、`vite.config.ts`（或等价的 `public/` / `new URL(..., import.meta.url)` 拷 dist）；Dockerfile 已 `npm ci`，不要另开安装路径。
- **思路：** 按 ADR 0015。`cdn` 指到自托管路径或用包内 CSS/JS。关闭 mermaid、KaTeX、图表、语音等额外 dist。工具栏去掉上传。不要把源码 paste 进 `components/ui/`。不要为了主题引入第二套 CSS 变量体系；fork 必要 CSS 接到现有 token（FullCalendar 先例：`frontend/src/styles/fullcalendar-theme.css`）。

---

## MarkdownEditor 与 MarkdownBody

- **目标：** 表单侧一个可视化+源码切换的编辑器；查看侧一个只渲染、可点 `@` 的只读体。三者详情只换这两件，不再各包一次 Vditor。
- **位置：**
  - `frontend/src/components/form/MarkdownEditor.vue`：`defineModel<string>`；默认模式 `wysiwyg`；可切源码/纯文本；`disabled`；高度适合「更多选项」折叠区，不要一开就是整页。
  - `frontend/src/components/common/MarkdownBody.vue`：只读渲染同一套 GFM；**先**用现有 `parseLinkedText`（`frontend/src/lib/linkedText.ts`）把合法 `@… (type.collection.id)` 变成站内链接，再交给 Vditor preview；不要第二套 mention 解析。
  - 动态入口类似 `frontend/src/components/calendar/index.ts` 的 `loadCalendarEngine`。
  - 单测：`frontend/src/components/form/__tests__/`、`frontend/src/components/common/__tests__/`。
- **思路：** 复用 `useHotkeys` 已忽略 `contenteditable`。输出 HTML 必须 sanitize（Vditor 自带过滤可作一层，不够就再包；禁止把用户 HTML 直接 `v-html`）。图片：不接 `upload`；粘贴图片不要转 data URI。`@` 补全 API 做成可选回调（03 再接到 `/api/v1/search`），本批可用桩。不要改 `SmartTextInput` / `LinkedText`（标题仍用它们）。不要动 widget 的 `WidgetLinkedText.vue`。
