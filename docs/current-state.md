# 当前实现状态

本页对应源码 `0eb40a9`，版本号为 `1.10.0rc1`，迁移到 `0050`。默认镜像 `v1.10.0-rc.1` 对应发布时的源码，迁移到 `0044`。请按实际部署版本选择指南。

## 产品边界

Meridian 是自托管的个人信息管理服务器，核心数据为日历、待办和联系人。用户通过 CalDAV、CardDAV、REST API、MCP 和 Web UI 访问同一领域服务。当前有多账号数据隔离；账号由管理员管理。日历共享、协作编辑和 ACL 尚未实现。实例级产品配置由所有用户共用。

“设置 → 我的数据”提供个人集合、版本记录和原文，“设置 → 外部同步”提供个人 CalDAV 和同步明细。管理员同样通过自己的账号使用这些功能。管理侧保留账号与凭证管理、实例策略、任务、审计和运行摘要。参见[接口和升级说明](04-url-namespace.md#多账号接口兼容性)及[插件待验事项](multiuser-plugin-followup.md)。


扩展和系统联动优先使用宿主 Plugin SDK、REST API 与 MCP。插件通过宿主提供的上下文和服务接入，插件专属协议及字段映射归插件维护。旧版插件在宿主进程内执行，[SDK v2](plugin-sdk-v2.md) 目录插件按调用启动独立 Python 子进程。两种路径均要求管理员审核并信任代码。

## 当前能力

| 状态 | 范围 | 依据与边界 |
|---|---|---|
| 已实现 | [项目、子项和快速新建](public/organize.md) | 项目跨日历，待办支持多级父项。日程、待办和工时各自指定项目。 |
| 已实现 | [个人凭据轮换](public/credentials.md)与[设备交换](plugin-sdk-v2.md#设备待办交换-v1) | 授权按插件和设备核对。客户端负责外部映射、重试和写前核对。 |
| 已实现 | [声明式项目页](plugin-sdk-v2.md#声明式项目页-v1) | 插件声明总览、明细、看板和时间线，用户分别授权。 |
| 已实现 | CalDAV / CardDAV、REST API、MCP、`/app` 用户界面、`/admin` 管理界面、`/widget` 看板 | 入口由 FastAPI 提供；测试分布在 `tests/` 与前端 Vitest / Playwright 配置中。客户端兼容性不等同于完整真机验收。 |
| 已实现 | [服务端崩溃记录](deployment-operations.md#服务端崩溃记录) | 正式服务入口在本机独立卷保留脱敏报告，重启后管理员可在日志页查看。 |
| 已实现 | PostgreSQL 持久化、Alembic 迁移、原始 iCalendar / vCard 数据及可重建投影 | `raw_data` 是 DAV 数据权威来源；投影服务 Web、REST、MCP 与搜索。最新迁移以源码为准。 |
| 已实现 | 用户数据写入管线、历史记录、回收/恢复、只读源覆盖层、资源评论和 Markdown 详情 | 产品边界和数据约束见 [架构文档](01-architecture.md)、[核心机制](05-core-mechanisms.md) 与 [ADR](adr/README.md)。 |
| 已实现 | 外部 CalDAV 日历单向同步、ICS 订阅、Highlights 派生日历及后台任务队列 | 当前代码提供同步任务和调度；不要描述为双向外部同步。 |
| 已实现 | Plugin SDK、个人访问令牌（PAT）及宿主和插件的分项授权、插件管理和示例插件 | 插件代码需重启加载。[SDK v2](plugin-sdk-v2.md) 使用独立环境和子进程，旧版仍在宿主进程内执行。设置热重载与代码加载的边界见 [ADR 0007](adr/0007-hot-reload-and-restart.md) 和 [Plugin API](14-plugin-api.md)。 |
| 已实现 | 用户在“设置 → 密码与凭证”自助管理 DAV、MCP、Widget 与 PAT 凭据 | DAV 默认永久，其余 Token 默认 90 天，四类可自定义期限；管理员只跨用户查看元数据与强制撤销。存量凭据不受迁移期限影响；接口和轮换边界见 [ADR 0019](adr/0019-credential-management.md)。 |
| 已移除 | 实验性 Python 自动化规则、webhook、资源触发与定时脚本 | 自动化专属 API、UI、worker、模型和规则表已移除。迁移 `0039` 删除存量规则、自动化队列消息及运行记录；通用任务队列和调度器保留。未来扩展优先使用 Plugin SDK、REST API 和 MCP，详见[ADR 0018](adr/0018-remove-python-automations.md)。 |
| 已废弃 | `MCP_SECRET` 环境变量鉴权方案 | 当前使用数据库中的 MCP token；旧方案不应再出现在新部署说明中。 |
| 已实现 / 待验证 | 容器部署 | 同时支持 Compose 管理 PostgreSQL 和既有外部 PostgreSQL；初始化、升级、备份恢复说明见[部署与运维](deployment-operations.md)，真实恢复演练尚未完成。 |

## 待验证

这些事项有实现或自动化测试覆盖，仍需目标客户端、真实部署或运维流程确认：

- Apple 日历 / 通讯录等 DAV 客户端的端到端兼容性，包括完整同步、重复事件、头像和字段保真。
- 外部 CalDAV 源的真实服务联调，以及同步异常和凭据轮换的运维验证。
- MCP 与目标 MCP 客户端（历史资料提到 Hermes）的真实连接和授权流程。
- 重叠日历布局、相近日历项、Widget 投屏 / OBS / 小窗等设备和窗口尺寸验收。相关记录见 [`archive/plans/`](archive/plans) 中的日历 UX 和 Phase 10 计划。
- 在隔离环境完成迁移升级及备份恢复演练，并验证优雅关闭和长期运行。操作说明已整理，但真实部署验收仍未完成，见[兼容性与发布计划](plan/phase-11-compatibility.md)。
- GitLab #41 是否已关闭及真实客户端手工复核结果；修复已由当前回归测试和历史 pipeline 记录覆盖，详见[归档缺陷](bugs/archive/2026-11-28/README.md)。

## 计划中与移除项

- **计划中：** Phase 11 兼容性测试与发布准备。已完成的计划移至 [`archive/plans/`](archive/plans)。
- **已完成的移除：** Python 自动化规则执行系统已从当前分支移除；迁移与不可逆数据影响见[变更记录](../CHANGELOG.md)。
- **扩展方向：** 通过 Plugin SDK、REST API 和 MCP 提供扩展能力。具体功能在单独设计和确认后进入计划。

## 技术栈

- 服务端：Python 3.13+、FastAPI / Starlette、SQLAlchemy 2 async、asyncpg、PostgreSQL、Alembic、Uvicorn。
- 协议与领域：icalendar、python-dateutil、vobject、lxml、官方 `mcp` Python SDK、APScheduler 和 PostgreSQL job queue。
- Web：Vue 3、TypeScript、Vite、Tailwind CSS、Pinia、Vue Router、TanStack Vue Query；Node 版本约束见 `frontend/package.json`。
- 开发与交付：uv workspace、Docker Compose 和 GitHub Actions。CI 分工、发布和容器安全说明见[部署与运维](deployment-operations.md)；详细分层与依赖方向见[架构文档](01-architecture.md)。
- [快速部署](public/quick-start.md)使用候选版 `v1.10.0-rc.1`，可拉取 Linux AMD64 和 ARM64 镜像。
