# Meridian 文档索引

本目录包含当前产品边界、工程架构、运行和开发说明、架构决策及历史记录。关于实现状态，请先读[当前状态](current-state.md)；状态结论按当前代码、测试和配置核对，不从旧计划的勾选项推断。

## 使用与搭建

### 面向公开用户

[中文用户指南](public/README.md) · [English user guide](public/en/README.md)

- [了解功能](public/product.md) · [搭建实例](public/quick-start.md) · [连接设备](public/clients.md)
- [工时与计时](public/time.md) · [常见问题](public/faq.md)

## 运维

[部署、升级与恢复](deployment-operations.md) · [设置](09-settings.md) · [任务](10-jobs.md) · [插件安装与授权](plugin-sdk-v2.md) · [维护风险](known-issues.md)

## 开发与贡献

[贡献指南](../DEVELOPMENT.md) · [开发环境](07-development-setup.md) · [开发约定](06-conventions.md)

### 产品与架构

| 文档 | 内容 |
|---|---|
| [00-product.md](00-product.md) | 产品定义、数据边界和长期设计背景。历史阶段描述需与[当前状态](current-state.md)对照。 |
| [01-architecture.md](01-architecture.md) | 分层、依赖方向、统一写入管线和技术选型。 |
| [02-project-structure.md](02-project-structure.md) | 源码目录和模块职责。 |
| [03-data-model.md](03-data-model.md) | 数据表、索引和迁移约定。 |
| [04-url-namespace.md](04-url-namespace.md) | DAV、REST、MCP 和 Web 路由。 |
| [05-core-mechanisms.md](05-core-mechanisms.md) | ETag、sync-token、时间模型、重复日程和历史版本。 |
| [插件 SDK v2](plugin-sdk-v2.md) | 目录安装、用户授权、独立进程与迁移限制，含离线示例。 |
| [14-plugin-api.md](14-plugin-api.md) | 个人访问令牌（PAT）、插件 API 权限与 SDK 数据视图。 |
| [插件快照对账](plugin-snapshot.md) | 来源范围、增量更新与删除保护。 |
| [多账号与插件兼容性](multiuser-plugin-followup.md) | 内置同步和管理接口变化、待验证的插件与后续 SDK 讨论。 |
| [插件权限与隔离设计](plugin-permissions-and-rpc.md) | 历史设计与验证矩阵，当前运行机制见 [SDK v2](plugin-sdk-v2.md)。 |
| [adr/](adr) | 已采纳或已记录的架构决策；保留决策沿革。 |

### 开发与运行

| 文档 | 内容 |
|---|---|
| [06-conventions.md](06-conventions.md) | 代码约定、测试层次和提交规范。 |
| [07-development-setup.md](07-development-setup.md) | 本地环境与常用命令。 |
| [09-settings.md](09-settings.md) | 运行时设置注册表。 |
| [10-jobs.md](10-jobs.md) | 后台任务、worker、CLI 和重启行为。 |
| [11-ui-design.md](11-ui-design.md) | Web UI 设计 token 和交互约定。 |
| [12-widget-ui.md](12-widget-ui.md) | `/widget` 今日看板契约。 |
| [13-ui-foundation.md](13-ui-foundation.md) | 前端技术栈和通用 UI 基线。 |

## 计划、问题、决定与归档

### 状态、问题与历史

- [计划入口](plan/README.md) · [Phase 11 计划](plan/phase-11-compatibility.md) · [架构决定](adr/README.md)
- [发布验收清单](public/release-checklist.md) · [候选版说明](release/v1.10.0-rc.1.md)

- [当前状态](current-state.md)：产品边界、已实现、待验证、计划中和已废弃 / 待移除能力。
- [后续代码与架构审查事项](known-issues.md)：源码审查发现的风险和核查方向。
- [变更记录](../CHANGELOG.md)：版本变更、移除项与数据迁移影响。
- [缺陷索引](bugs/README.md)：当前缺陷记录与已完成问题归档。
- [文档归档](archive/README.md)：已完成或被后续方向取代的开发计划，以及工程历史。
- [研究资料](research)：按原始时间和范围理解的历史资料。

完成的 Phase 0–10 与功能批次已从活跃计划目录移至 [`archive/plans/`](archive/plans)。计划文档保留历史背景；当前实现状态以源码、测试及[当前状态](current-state.md)为准。
