# 资源评论（GitLab #33）

为事件、待办、联系人提供多条可单独管理的富文本评论；评论按时间展示，可新增、编辑、删除，并通过 WebUI、REST API、MCP 访问，不进入 CalDAV/CardDAV。

对照：[GitLab #33](https://code.everpast.cn/hexianglong/Meridian/-/work_items/33)、[ADR 0012](../../../adr/0012-sidecar-webui-domains.md)、[ADR 0014](../../../adr/0014-readonly-calendar-overlay.md)、[ADR 0015](../../../adr/0015-markdown-details.md)、[00-product](../../../00-product.md)、[03-data-model](../../../03-data-model.md)、[11-ui-design](../../../11-ui-design.md)。

## 怎么做

一次只做一批。做完再开下一批。

- 子代理模型：无额外要求时不指定 `model`（走自动/继承）；用户点名再用指定模型
- **可并行**：文档里写了「并行」且互不抢同一文件的项，同一消息里最多 4 路，创建并行子代理后**必须**等待所有子代理完成，每次新任务开始前必须检查是否有在跑的子代理，有则先等待
- **须串行**：同一文件、有依赖、或后一步要吃前一步结果
- **不必拆**：两三步的小改主会话直接做
- 主会话拆范围、收口、跑相关测试。子代理不要 commit

范围大的批次条数少；小改多条捆在一起。复杂项一批只做一两个。

## 批次

| 批 | 范围 | 条数 | 为什么现在做 |
|---|---|---:|---|
| [01](01-comment-contract.md) | 大 | 2 | 先明确评论数据与资源/overlay-add 的身份和生命周期，再建表与开放接口 |
| [02](02-comment-domain-api.md) | 大 | 1 | 按统一契约实现持久化、领域服务与 REST，供 MCP 和 WebUI 消费 |
| [03](03-comment-mcp-webui.md) | 大 | 2 | REST 契约稳定后并行接入 MCP 与 WebUI，避免两套交互各自定义评论语义 |

## 需求 / 决策落在哪一批

| 原句 / 决策 | 批 |
|---|---|
| 待办、事件、联系人支持多条评论，按时间展示 | 01、02、03 |
| 评论可从详情快速新增、查看、编辑、删除 | 02、03 |
| 评论正文支持富文本 | 01、03（沿用 ADR 0015 的 Markdown/GFM 与现有编辑、渲染组件） |
| 评论仅在 WebUI、REST API、MCP 可见；不进 DAV | 01、02、03 |
| 评论覆盖普通资源与只读日历的 overlay-add 项 | 01、02、03 |
| 重复事件各 occurrence 共用同一条评论列表 | 01、02、03 |
| 评论与原有 DESCRIPTION / NOTE 字段分开；不改 #24 的单字段 Markdown 能力 | 01、02、03 |
