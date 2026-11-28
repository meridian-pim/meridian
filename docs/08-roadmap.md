# 开发路线图

当前执行状态以 [`current-state.md`](current-state.md) 为准。旧阶段计划保存在 [`archive/plans/`](archive/plans)，用于追溯需求和实现过程。

## 当前阶段

| 阶段 | 状态 | 计划 |
|---|---|---|
| Phase 11：兼容性测试与发布准备 | 未开始 | [任务与验收标准](plan/phase-11-compatibility.md) |

Phase 0–10 及已实施功能批次已经落地，旧计划已归档。阶段计划中的勾选状态不再作为当前源码状态的权威来源。客户端、真实部署和运维验收仍有未完成事项，见[当前状态](current-state.md#待验证)。

## 需要持续维护的工作

- 将真实客户端兼容问题加入 `tests/fixtures/` 和回归测试，再修改协议实现。
- 推翻已有架构决定时，在 [`adr/`](adr) 新增 ADR；已经实施的 ADR 继续保留。
- 处理数据格式、鉴权、备份或迁移的重大变更时，同步更新部署与恢复说明。
- 扩展与外部集成优先通过 Plugin SDK、REST API 和 MCP；实验性 Python 自动化规则系统已移除，见[变更记录](../CHANGELOG.md)。
