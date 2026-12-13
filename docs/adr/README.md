# 架构决策记录（ADR）

每条 ADR 记录一个**有取舍的**决定：为什么这么做、否决了什么、代价是什么。

不需要为"显然的"选择写 ADR。需要写的是那些三个月后自己会问"当初为什么不用更简单的
那种做法"的决定。

## 格式

```markdown
# NNNN · 标题

- 状态：提议 | 已采纳 | 已废弃 | 被 NNNN 取代 | 被 NNNN 补充
- 日期：YYYY-MM-DD

## 背景
## 决策
## 否决的方案
## 后果
```

## 规则

- 序号递增，不复用。
- 已采纳的 ADR **不修改正文**。改变主意就写新的一条，并把旧的状态改为
  "被 NNNN 取代"。若新决定只是补充而非推翻，旧条状态改为「被 NNNN 补充」，
  正文仍不改。
- 推翻 `docs/01`–`08` 里的既有设计时，必须先有 ADR。

## 索引

| 编号 | 标题 | 状态 |
|---|---|---|
| [0001](0001-raw-data-as-source-of-truth.md) | 原始协议数据为最终事实来源 | 被 0012、0014 补充 |
| [0002](0002-collection-scoped-sync-seq.md) | sync 序号用 collection 级计数器而非数据库 sequence | 已采纳 |
| [0003](0003-compat-dav-field-merge.md) | Compat DAV 采用字段级合并而非标题标签还原 | 已采纳 |
| [0004](0004-two-tier-settings.md) | 功能性配置进数据库注册表 | 被 0007 补充 |
| [0005](0005-highlights-yearly-events.md) | Highlights 逐年物化，取代一条 YEARLY RRULE | 已采纳 |
| [0006](0006-jobs-platform.md) | 统一任务平台：PostgreSQL 队列 + 进程内 worker | 已采纳 |
| [0007](0007-hot-reload-and-restart.md) | 热重载优先，少数键重启生效 | 被 0008 补充 |
| [0008](0008-mcp-token-auth.md) | MCP 用哈希 token 表鉴权，删除 MCP_SECRET | 被 0019 补充 |
| [0009](0009-mcp-tool-conventions.md) | MCP 工具约定 | 被 0014 补充 |
| [0010](0010-frontend-component-library.md) | Web UI 采用现成组件库，不自己攒一套 | 被 0015 补充 |
| [0011](0011-widget-dashboard-and-url-token.md) | Widget 做成 Glance 风格信息看板，并用 URL 长效 token 鉴权 | 被 0019 补充 |
| [0012](0012-sidecar-webui-domains.md) | sidecar 领域承载 WebUI 专属功能 | 被 0014、0015 补充 |
| [0013](0013-plugin-runtime.md) | 插件运行时：启动加载、重启换代码、设置分两套入口 | 已采纳 |
| [0014](0014-readonly-calendar-overlay.md) | 只读日历覆盖层 | 被 0018 补充 |
| [0015](0015-markdown-details.md) | 详情 Markdown 存在协议字段里 | 已采纳 |
| [0016](0016-error-log-store.md) | 进程错误日志入库，与任务/审计分渠 | 已采纳 |
| [0017](0017-resource-comments.md) | 资源评论作为独立 sidecar | 已采纳 |
| [0018](0018-remove-python-automations.md) | 移除进程内 Python 自动化规则 | 已采纳 |
| [0019](0019-credential-management.md) | 统一用户访问凭据管理与生命周期 | 已采纳 |
