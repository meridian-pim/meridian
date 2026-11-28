# 富文本详情（GitLab #24）

待办 / 日历 / 联系人**详情**支持 Markdown：Web 用 Vditor 可视化编辑，可切纯文本源码；查看时渲染 GFM。源码写入现有 iCalendar `DESCRIPTION` / vCard `NOTE`。DAV 客户端看见 Markdown 文本。

对照：[GitLab #24](https://code.everpast.cn/hexianglong/Meridian/-/work_items/24)、[ADR 0010](../../../adr/0010-frontend-component-library.md)、[0012](../../../adr/0012-sidecar-webui-domains.md)、[0001](../../../adr/0001-raw-data-as-source-of-truth.md)、[00-product](../../../00-product.md) §七 / §八.2 / §十二.1 / §二十四、[05-core-mechanisms](../../../05-core-mechanisms.md) `#tag`、[11-ui-design](../../../11-ui-design.md) §2 / §6.3 / §7.1 / §10.2a。本轮新 ADR 在 [01](01-adr-and-contracts.md)。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理 `model`：**`cursor-grok-4.6-xhigh`**
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---|---|
| [01](01-adr-and-contracts.md) | 大 | 2 | 先钉死存哪、语法档、Vditor、`#`/`@` 分工，后面实现才不会各写一套 |
| [02](02-vditor-wrapper.md) | 大 | 2 | 自托管 Vditor 封装（编辑 + 查看），三个表单/详情都只换这一对组件 |
| [03](03-edit-fields.md) | 中 | 4 | 三个详情输入换上编辑器；联系人 NOTE 不再剥 `#tag` |
| [04](04-view-render.md) | 中 | 3 | 三个详情查看渲染 Markdown，并保留 `@` 跳转 |

默认一次只做一批。文件不重叠时：

- **01 完成后** 做 02（须串行；封装以 ADR 的语法档和禁止 CDN 为准）。
- **02 完成后**：03 与 04 **可同一轮**（编辑表单 vs 查看组件，文件不重叠）。若同一轮：先开 03 的最多 4 路，等齐再开 04，不要七路一起上。
- 不要和 02 同时改 `frontend/package.json`。

没写「并行」的项，执行时当串行或主会话做。

## 需求 / 决策落在哪一批

| 原句 / 决策 | 批 |
|---|---|
| GitLab #24 支持富文本详情 | 全部 |
| 待办、日历、联系人详情输入支持 markdown | 03 |
| 现成完善可视化 markdown 编辑器 | 01、02（Vditor） |
| 支持纯文本编辑模式 | 01、02 |
| WebUI 查看渲染 markdown | 04 |
| 只做事件描述、待办描述、联系人备注 | 03、04 |
| 源码写入现有 DESCRIPTION/NOTE；DAV 看见 markdown 文本 | 01 |
| `#` 在详情里当 markdown；标签只在标题/姓名上抽 | 01、03 |
| `@` 仍可插入并在查看时点进详情 | 02、03、04 |
| 图片只允许 URL，不上传、不 data URI | 01、02 |
| GFM 子集；关 mermaid / KaTeX / 原始 HTML | 01、02 |
| 打开编辑默认所见即所得，可切源码 | 01、02 |

## 本轮明确不做

- 工时 `description`、Widget、搜索 snippet、命令面板、日历条悬停、集合 `calendar-description`、标题/姓名 markdown、管理端 debug、历史 diff。
- 新表、字段级 content-type、`X-ALT-DESC` / HTML 双写、sidecar 存正文。
- 图片上传、粘贴转 data URI、附件库。
- mermaid、KaTeX、markdown 里的原始 HTML。
- 改 overlay 引擎、插件、自动化；重写已采纳 ADR 正文；重写 `docs/plan/phase-*.md`。
- 把 Vditor 放进 `components/ui/`，或再做一套详情面板。
- 为渲染 markdown 改 REST/MCP schema（现有 `string` 即可）。
