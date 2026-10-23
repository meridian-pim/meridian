# 03 · MCP 与 WebUI 评论体验

状态：已完成

范围：**大**（三类详情复用统一评论体验，并提供 MCP 的 CRUD 工具）。本批 2 条。

主要文件：`src/meridian/mcp/tools/`、`frontend/src/api/`、`frontend/src/components/common/`、`frontend/src/components/calendar/EventDetails.vue`、`frontend/src/components/tasks/TaskDetailSummary.vue`、`frontend/src/components/contacts/ContactDetail.vue`。

不要顺手改：[01](01-comment-contract.md) 的持久化契约与 [02](02-comment-domain-api.md) 的领域/API；不改详情原有 DESCRIPTION / NOTE 编辑，不改搜索摘要、列表预览、Widget、工时、历史 diff 或 overlay 的 patch/hide。

## 怎么做

**必须等 02 完成后再开始。之后两路并行：MCP 与 WebUI 文件互不重叠。**

1. （可并行，MCP 一路）新增 MCP 评论列表/创建/更新/删除工具，复用评论领域服务；注册文件与工具文件若多人协作需明确唯一负责人，避免同时改 `src/meridian/mcp/tools/__init__.py`。
2. （可并行，WebUI 一路）先新增共享评论 API 客户端与通用详情评论组件，复用 `MarkdownEditor`、`MarkdownBody` 和现有 UI 控件；组件接口稳定后，再把它按同一交互接到事件、待办、联系人详情。三个详情挂载点可分路并行，但同一 Vue 文件只能由一路修改。
3. 两路完成后由主会话收口，核对 REST/MCP/WebUI 对同一条评论的目标、权限、Markdown 和删除结果一致。

MCP 工具测试及评论组件/三类详情的相关测试沿用模块既有位置；子代理不 commit。不要并行修改评论共享组件与其接口尚未稳定的详情调用方。

---

## MCP 提供评论 CRUD 工具

- **目标：** MCP 客户端可以列出、添加、编辑、删除事件、待办、联系人和 overlay-add 项目的评论，并与 REST 返回同一评论模型和 Markdown 源码。
- **位置：** `src/meridian/mcp/tools/` 中独立的评论工具模块、`src/meridian/mcp/tools/__init__.py` 注册入口；复用 02 的领域服务和工具鉴权约定。
- **思路：** 工具输入显式携带目标类型与稳定目标标识、评论 ID/正文；沿用 MCP 既有描述和错误返回风格。工具模块之外不重复实现目标解析/持久化，不扩展为通用注释平台，也不改现有 event/task/contact 工具的其他能力。

## WebUI 详情展示与管理评论

- **目标：** 事件、待办和联系人详情在评论区显示时间排序的多条富文本评论；用户可从区块旁快速新增，并编辑或删除单条评论。加载、空态、保存、删除、错误反馈清晰，窄屏与桌面详情行为一致。
- **位置：** 新增 `frontend/src/api/comments.ts` 和通用 `frontend/src/components/common/ResourceComments.vue`；挂载到 `EventDetails.vue`、`TaskDetailSummary.vue`、`ContactDetail.vue`，沿用现有 `ResponsiveDetailPanel` 详情壳。复用 `form/MarkdownEditor.vue`、`common/MarkdownBody.vue`，通过 `@/api/client` 访问 REST。
- **思路：** 三类详情传入同一目标描述，不各自实现评论列表或编辑器；评论正文按 ADR 0015 的 GFM 子集渲染并消毒。用现有确认/Toast/按钮模式承接删除、成功与失败；不改变详情原有描述/备注字段及其 `@` 链接行为。
