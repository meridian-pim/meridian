# 02 · 评论领域与 REST API

状态：已完成

范围：**大**（引入 sidecar 持久化、目标解析与一组 CRUD 契约）。本批 1 条。

主要文件：`src/meridian/db/models/`、`src/meridian/db/migrations/versions/`、`src/meridian/domain/`、`src/meridian/api/schemas/`、`src/meridian/api/v1/`、`frontend/src/api/generated/schema.d.ts`。

不要顺手改：[01](01-comment-contract.md) 负责文档与契约；[03](03-comment-mcp-webui.md) 负责 MCP 工具、WebUI 组件与详情挂载。不要把评论并入 `time_records`、`calendar_overlays`、`raw_data` 或搜索摘要。

## 怎么做

**同一后端垂直切片由主会话或一路子代理串行完成。**

1. 等 01 的 ADR 契约完成，再实现 sidecar 模型和 Alembic migration；迁移父版本以实施时的 Alembic head 为准。
2. 完成并验证目标解析、领域仓储/服务后，再添加 REST schema/router 和路由注册；API 必须共用同一领域服务。
3. 更新并核对生成的 TypeScript API schema 和 API 客户端类型；完成本批后才能开始 03。

涉及后端的相关单元/API 测试应覆盖资源类型约束、overlay-add 目标解析、列表排序、创建/更新/删除与隔离校验；不在计划执行时把本地测试套件作为提交门槛。

---

## 提供统一的评论持久化与 REST CRUD

- **目标：** WebUI、REST API 和 MCP 共用一个服务，支持对事件系列、待办、联系人以及 overlay-add 目标列出按创建时间排序的评论，并新增、编辑、删除单条评论。重复事件的所有 occurrence 共用系列评论。正文以 Markdown 源码保存；所有读写校验目标归属和可评论类型。
- **位置：** 参照 `src/meridian/db/models/time_record.py`、`src/meridian/domain/time_records/`、`src/meridian/api/v1/time_records.py`、`src/meridian/api/schemas/time_records.py`；路由装配在 `src/meridian/api/v1/__init__.py`，模型注册与 schema 导出也需检查。关联身份依 [01](01-comment-contract.md) 的 ADR 实现；overlay-add 解析可参考 `src/meridian/domain/overlay/resolve.py`。
- **思路：** 建评论专属 sidecar 表与领域模块，复用类型化模型、仓储/服务、schema 和 `ApiSession`/`ApiUser` 约定，不造通用 EAV。REST 提供列表、创建、单条更新和删除；列表按创建时间稳定排序，重复事件以底层系列资源作为目标。确保用户不能跨账号访问，也不能把评论挂到 overlay patch/hide。更新评论只更新 sidecar，不改资源 ETag、版本、同步序号或 DAV 内容。不要顺手改已有资源写入、overlay patch、全文搜索或历史记录。
