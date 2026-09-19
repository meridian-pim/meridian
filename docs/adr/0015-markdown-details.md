# 0015 · 详情 Markdown 存在协议字段里

- 状态：已采纳
- 日期：2026-09-19

## 背景

GitLab #24 要求待办、日历、联系人的**详情**支持 Markdown：Web 用现成可视化编辑器，
可切纯文本源码；查看时渲染。今天这些字段是 iCalendar `DESCRIPTION` / vCard `NOTE`
的无格式 TEXT，Web 用 `SmartTextInput` 编辑、`LinkedText` 按换行 + `#`/`@` 显示。

[0012](0012-sidecar-webui-domains.md) 的判据是：「外部 CalDAV 客户端要看见或保留它吗？」
描述/备注本来就是协议字段，客户端已经看得见。把正文再拆一份 sidecar 或 `X-ALT-DESC`
HTML，会变成两份真相。[0010](0010-frontend-component-library.md) 要求用现成库，
不自造编辑器，新增 npm 包记在 [11-ui-design.md](../11-ui-design.md) §2。

权威存储仍是 [0001](0001-raw-data-as-source-of-truth.md) 的 `raw_data`；本条不推翻。

## 决策

1. **源码进现有协议字段，不新列、不 sidecar。**
   事件/待办描述 = iCalendar `DESCRIPTION`；联系人备注 = vCard `NOTE`。
   投影仍是 `calendar_index.description` / `contact_index.notes`。
   Web / REST / MCP 读写 **Markdown 源码字符串**。不增加字段级 content-type，
   不写 `X-ALT-DESC` / `ALTREP`，不为正文新建 sidecar 表。

2. **DAV 客户端看见源码当纯文本。**
   这是代价，不是 bug。其它客户端不会渲染 GFM；往返只保证 RFC TEXT 转义与折行。

3. **范围仅三块详情。**
   事件描述、待办描述、联系人备注。标题 / 姓名仍走 `SmartTextInput`（`#tag` + `@`）。
   工时 `description`、Widget、搜索卡片、日历条悬停、集合 `calendar-description`、
   管理端 debug、历史 diff 本轮不做。

4. **编辑器是 npm `vditor`（MIT）。**
   默认模式 `wysiwyg`，可切源码/纯文本。静态资源**自托管**（包内 `dist`），
   禁止运行时请求公网 CDN。大包像 FullCalendar 一样动态 import。
   Vue 封装放 `frontend/src/components/form/MarkdownEditor.vue`（编辑）与
   `frontend/src/components/common/MarkdownBody.vue`（查看），**不进** `components/ui/`，
   不另做一套详情面板。

5. **语法是 GFM 子集。**
   标题、列表、任务列表、表格、代码、引用、链接、粗斜体、删除线。
   关闭 mermaid、KaTeX、原始 HTML。图片只允许 `![alt](url)`，禁止上传，
   禁止把粘贴图片写成 data URI。

6. **可视化/预览产生的 HTML 必须消毒。**
   禁止把用户 HTML 裸 `v-html`。封装层负责 sanitize。

7. **`#` 在详情里是 Markdown；`#tag` 糖收窄。**
   `#tag` 只从事件/待办 **SUMMARY** 和联系人 **FN** 末尾抽取，**不再**从 `NOTE`
   （以及描述）抽取。详情编辑器不做标签补全。

8. **`@` 仍按纯文本写入原字段。**
   格式不变：`@显示名称 (event.<collection_id>.<resource_id>)`（`task.` / `contact.`
   同理）。查看时合法引用链到响应式详情面板。不增加 iCalendar/vCard 私有字段。

9. **不改 REST / MCP schema。**
   `description` / `notes` 已是 `string | null`。只读集合上改描述仍走 overlay
   字段补丁（[0014](0014-readonly-calendar-overlay.md)），补丁值同样是源码字符串。

## 否决的方案

**A. Web 专用 sidecar 存 Markdown/HTML**
描述/备注是外部客户端本来就会看见的字段，0012 判据指向 `raw_data`，不是 sidecar。
两份正文会分叉。否决。

**B. 源码进 DESCRIPTION，再生成 `X-ALT-DESC` HTML**
仓库没有这条属性；双写会在 Compat 合并和 REST `replace("DESCRIPTION")` 时丢掉参数。
否决。

**C. 字段级 content-type 列**
现有 TEXT 已够存源码；多一列要迁移、OpenAPI、投影重建，对 DAV 无意义。否决。

**D. Tiptap / ProseMirror 当权威**
#24 要的是 Markdown 源码进协议字段，不是编辑器文档 JSON。否决。

**E. md-editor-v3 仅源码 + 预览充当「可视化编辑器」**
#24 点名可视化编辑，并要纯文本模式。Vditor 自带 wysiwyg / 源码。否决（作为本轮选型）。

**F. 第二套详情壳或把 Vditor 放进 `components/ui/`**
[11-ui-design.md](../11-ui-design.md) §7.1 已统一 `ResponsiveDetailPanel`；`ui/` 只许
shadcn CLI。否决。

**G. 为 Markdown 改 REST/MCP schema 或搜索去标记**
现有字符串通道足够。否决。

## 后果

**好的：**

- 实现可以只改 Web 封装和三个表单/详情，不必动写入管线与 OpenAPI。
- 0012 判据保持干净：协议正文仍在 `raw_data`。
- `#` 不再和 Markdown 标题抢联系人备注。

**代价：**

- Apple / Thunderbird 等会把 `**粗体**` 当字面量显示。
- REST 一旦 PATCH `description`，仍会丢掉该条 `DESCRIPTION` 上已有参数（现状，不是本条引入）。
- Vditor 体积大，必须懒加载并自托管 dist，主题要接到现有 `.dark` token。
- 联系人历史上靠备注末尾 `#tag` 打标签的写法失效，改走姓名或标签控件。
