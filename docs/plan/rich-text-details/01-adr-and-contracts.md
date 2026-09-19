# 01 · ADR 与产品契约

状态：已完成

范围：**大**（存储、语法、编辑器、`#`/`@` 分工都写在这里，后面批次只引用）。本批 2 条。

主要文件：`docs/adr/0015-markdown-details.md`、`docs/adr/README.md`、`docs/00-product.md`、`docs/05-core-mechanisms.md`、`docs/11-ui-design.md`、`docs/06-conventions.md`（仅当要补一句前端依赖闸门时）。

不要顺手改：[02](02-vditor-wrapper.md) 的 `package.json` / Vue 封装、[03](03-edit-fields.md) 的表单、[04](04-view-render.md) 的查看组件。已采纳 ADR **不改正文**。不要重写 `docs/plan/phase-*.md`。不要补 `docs/03-data-model.md` 的 `time_records` 文档债。

## 怎么做

**须串行：先 ADR，再改产品/机制/UI 文档。** 同决策文件不要并行改。

1. （须串行 / 主会话或一路子代理）写 ADR 0015，并把 0010 / 0012 的索引状态改为「被 0015 补充」（0012 已是被 0014 补充，写成被 0014、0015 补充）。完成前不要改 `11-ui-design` §10.2a。
2. （须串行，等第 1 步）按 ADR 改 `00-product`、`05-core-mechanisms`、`11-ui-design`。
3. 子代理 `model`：**`cursor-grok-4.6-xhigh`**。不要同时改 `docs/03-data-model.md`。

做完跑：无代码测试。主会话核对 ADR 编号与 `docs/adr/README.md` 表一致。子代理不要 commit。

---

## 写 ADR 0015：详情 Markdown 存在协议字段里

- **目标：** 三个月后不必争论「Markdown 存在哪、DAV 看见什么、为什么是 Vditor、描述里的 `#` 还是不是标签」。
- **位置：** `docs/adr/0015-markdown-details.md`；索引 `docs/adr/README.md`。补充 0010（现成库）和 0012（这条正文不是 sidecar）。不推翻 0001：权威仍是 `raw_data` 里的协议 TEXT。
- **思路：** 写清并否决备选。要点必须包含：
  - **存：** 事件/待办描述 = iCalendar `DESCRIPTION`；联系人备注 = vCard `NOTE`。投影列仍是 `calendar_index.description` / `contact_index.notes`。Web / REST / MCP 读写**源码字符串**，不新列、不 sidecar、不 `X-ALT-DESC`。
  - **DAV：** 其它客户端看见 Markdown 源码当纯文本。这是代价，不是 bug。
  - **范围：** 仅这三块详情。标题/姓名仍走 `SmartTextInput`。工时、Widget、搜索卡片、集合说明本轮不做。
  - **编辑器：** npm `vditor`（MIT）。默认 `wysiwyg`，可切源码/纯文本。静态资源**自托管**，禁止运行时打公网 CDN。大包像 FullCalendar 一样动态 import。组件放 `components/form/` 与 `components/common/`，**不进** `ui/`。
  - **语法：** GFM 子集（标题、列表、任务列表、表格、代码、引用、链接、粗斜体、删除线）。关闭 mermaid、KaTeX、原始 HTML。图片只允许 `![alt](url)`，禁止上传和 data URI。
  - **消毒：** 查看/可视化产生的 HTML 必须 sanitize；仓库今天没有消毒器，封装层自带，禁止裸 `v-html` 用户 HTML。
  - **`#` / `@`：** 详情正文里 `#` 是 Markdown。`#tag` 糖只从事件/待办 **SUMMARY** 和联系人 **FN** 末尾抽，**不再**从 `NOTE` 抽。`@` 仍按纯文本写入原字段（`@显示名称 (event.collection.id)`），查看时链到详情。
  - 否决：sidecar HTML、字段 content-type、Tiptap 存 ProseMirror JSON、md-editor-v3 仅源码+预览充当「可视化」、第二套详情壳、改 REST schema。

---

## 改产品与 UI 契约

- **目标：** `00` / `05` / `11` 与 0015 同一套句子；实现批次只引用不另发明。
- **位置：**
  - `docs/00-product.md`：§七.3 `#tag` 明确**不含**描述/备注；§七.4 `@` 仍写入描述/备注；§八.2 / §十二.1 / §二十四 写清 Web 编辑可视化+源码、查看渲染 GFM，存储仍是协议 TEXT。
  - `docs/05-core-mechanisms.md` `#tag` 输入语法：联系人只剥 **FN**，不剥 **NOTE**。
  - `docs/11-ui-design.md` **§2** 依赖表加一行 Vditor（用途：详情 Markdown 编辑与预览；备注：动态导入、自托管 dist、禁止 CDN）。**§6.3** 点名 `MarkdownEditor` / `MarkdownBody` 为跨领域原语。**§10.2a**：标题/姓名仍 `SmartTextInput`；描述/备注改走 Markdown 编辑器；详情渲染改 Markdown + 合法 `@` 链接；描述里的 `#` 不再当标签补全。
- **思路：** 只改富文本相关段落。`docs/plan/README.md` 已由本轮计划挂链。不要重写 overlay 刚补的 §3.4 / §9.5 / §15。不要改 `phase-08-user-web-ui.md`。
