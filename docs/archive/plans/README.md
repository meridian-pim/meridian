# 历史计划与实施记录

本目录收纳已经落地或不再作为当前执行计划的阶段和功能文档。它们记录了需求来源、设计选择和实现过程，部分勾选项、客户端验收或旧 Issue 状态并未同步，不能作为当前完成状态的依据。当前状态与未完成的人工验证项见 [`../../current-state.md`](../../current-state.md)。

| 归档项 | 内容 | 当前处理 |
|---|---|---|
| [日历总览](calendar-overview/README.md) | 日期导航、筛选、计划和实际工时对照 | 两批已本地验收，实体机与输入法待验证。 |
| `phase-00`–`phase-10` | 基础架构、DAV、设置、任务、REST、MCP、Web UI 与 Widget 阶段计划 | 对应功能已在当前源码中落地；个别真机、外部客户端和部署验收仍待验证。 |
| `plugin-support/` | 插件运行时、SDK、管理 UI 与示例插件 | 已实现；插件运行在宿主进程中，第三方代码不隔离。 |
| `plugin-sdk-gaps/` | SDK 通用能力及插件客户端 API | 批次 01–09 已落地；以当前 [`../../14-plugin-api.md`](../../14-plugin-api.md) 和源码为准。 |
| `readonly-calendar-overlay/` | 只读源覆盖层和删除语义 | 批次 01–12 已完成；少数客户端交互仍列入人工验证。 |
| `rich-text-details/`、`resource-comments/` | Markdown 详情和资源评论 | 已实现；协议边界见 ADR 0015、0017。 |
| `admin-logs-and-tasks/`、`calendar-ux/` | 管理端任务/日志与日历交互批次 | 已实现；日历重叠布局和关联项仍有手工验收记录。 |

历史材料中的自动化规则执行系统已从当前代码移除。后续通用扩展与外部集成优先使用 Plugin SDK、REST API 和 MCP；移除决策与存量数据影响见 [ADR 0018](../../adr/0018-remove-python-automations.md) 和[变更记录](../../../CHANGELOG.md)。
