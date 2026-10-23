# 01 · 评论数据与对象契约

状态：已完成

范围：**大**（需要同时覆盖权威资源和没有 `dav_resources` 行的 overlay-add 项）。本批 2 条。

主要文件：`docs/adr/0017-resource-comments.md`、`docs/adr/README.md`、`docs/03-data-model.md`、`docs/00-product.md`。

不要顺手改：具体迁移、模型、领域服务与 API 放在 [02](02-comment-domain-api.md)；MCP 和 WebUI 放在 [03](03-comment-mcp-webui.md)。不要重写 `docs/plan/phase-*.md`，不要改 `DESCRIPTION` / `NOTE` 的既有 Markdown 语义。

## 怎么做

**同一决策先落 ADR，再同步产品与数据模型文档；主会话一次收口。**

1. 先新增 ADR 0017，记录评论与原始协议字段分离、Markdown 内容契约、普通资源与 overlay-add 的对象身份和生命周期；完成前不要改产品/数据模型说明。
2. 等 ADR 定稿后，更新 ADR 索引、产品范围和数据模型概览；只改评论相关段落。
3. 文档审阅后再开始 02；不要同时实现持久化或接口。

本批只改文档，不跑测试。

---

## 为资源评论建立独立 sidecar 契约

- **目标：** 对事件、待办、联系人及 overlay-add 项，定义可按时间列出、单条新增/编辑/删除的评论实体；重复事件的各 occurrence 共用系列评论。评论用 Markdown 源码字符串，复用 GFM/sanitize 约定；不替代或修改现有 DESCRIPTION / NOTE。
- **位置：** 新增 `docs/adr/0017-resource-comments.md`，索引 `docs/adr/README.md`；遵循 `docs/adr/0012-sidecar-webui-domains.md`、`0014-readonly-calendar-overlay.md`、`0015-markdown-details.md`。
- **思路：** sidecar 存储，不进入 raw_data、resource_versions、DAV 导出或 sync_seq。为普通事件/待办/联系人和 overlay-add 定义稳定且可校验的目标身份；明确目标类型约束、资源/overlay 删除时评论的生命周期、按创建时间的稳定排序及创建/更新时间语义。重复事件按底层系列资源共享评论，不按 occurrence 拆分。overlay-add 关联只针对 `kind=add`，不要误挂到 patch/hide 行。新 ADR 编号以实施时的最大编号为准，若本计划先行变化则顺延。

## 同步产品与数据模型说明

- **目标：** 产品范围、sidecar 总览和对象身份说明与 ADR 一致，执行时不需要重新推断评论是否进入 DAV 或如何关联 overlay-add。
- **位置：** `docs/00-product.md` 的详情能力说明；`docs/03-data-model.md` 的表分组和 sidecar 说明；`docs/adr/README.md` 的新 ADR 索引。
- **思路：** 只补评论实体、覆盖资源类型、API/MCP/WebUI 可见范围及生命周期摘要。保留 #24 的 `MarkdownEditor` / `MarkdownBody` 和字段级 `DESCRIPTION` / `NOTE` 契约；不重写已有 ADR 正文、Phase 计划或协议字段说明。
