# Meridian 文档索引

先看[当前状态](current-state.md)，核对部署版本。默认候选镜像和源码构建支持的功能有差异。

<a id="使用与搭建"></a>

<a id="面向公开用户"></a>

## 用户指南

[简体中文](public/README.md) · [English](public/en/README.md)

[项目和快速新建](public/organize.md) · [工时](public/time.md) · [凭据和插件](public/credentials.md) · [客户端](public/clients.md) · [常见问题](public/faq.md)

<a id="运维"></a>

## 部署与运维

[部署入门](operations/README.md) · [English](operations/en/README.md) · [首次启动](public/quick-start.md) · [升级、备份与恢复](deployment-operations.md) · [配置](09-settings.md) · [后台任务](10-jobs.md) · [已知问题](known-issues.md)

## 开发与贡献

[插件开发入门](developers/plugins.md) · [English](developers/en/plugins.md) · [SDK 示例](../sdk/README.md) · [贡献指南](../DEVELOPMENT.md) · [本地环境](07-development-setup.md) · [开发约定](06-conventions.md)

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

<a id="状态问题与历史"></a>

### 当前工作

- [当前实现状态](current-state.md) · [路线图](08-roadmap.md) · [发布兼容性计划](plan/README.md)
- [架构决策](adr/README.md) · [待验证的插件行为](multiuser-plugin-followup.md) · [缺陷记录](bugs/README.md)
- [发布验收清单](public/release-checklist.md) · [候选版说明](release/v1.10.0-rc.1.md) · [依赖许可证](release/dependency-license-audit.md)

### 发布与历史

[历史身份整理方案](release/git-identity-history-rewrite.md)记录旧平台迁移过程。发布检查以[当前清单](public/release-checklist.md)为准。

[版本变更](../CHANGELOG.md) · [归档目录](archive/README.md) · [完成的凭据管理计划](archive/plans/credential-management/README.md) · [研究资料](research)
